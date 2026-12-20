"""Public widget lead, escalation, feedback and event endpoints."""

from __future__ import annotations
from typing import Optional
from fastapi import (
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Request,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.conversation import (
    Conversation,
    ConversationStatus,
)
from app.database.models.widget_event import WidgetEventType
from app.database.models.widget_session import WidgetSession
from app.database.session import get_db
from app.schemas.widget import (
    WidgetEscalateRequest,
    WidgetEventRequest,
    WidgetFeedbackRequest,
    WidgetLeadRequest,
    WidgetOk,
)
from app.services import widget_service
from app.services import escalation_service
from app.services import lead_service
from app.services import notifications
from fastapi import APIRouter
from app.api.widgets.public_guards import (
    _load_live_widget,
    _check_rate,
    _check_ip_rate,
    _session_token_matches,
    _presented_token,
    _find_visitor_session,
    _authorized_visitor_session,
)

router = APIRouter(tags=["widget-public"])


@router.post("/lead", response_model=WidgetOk, summary="Capture a lead")
async def widget_lead(
    payload: WidgetLeadRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> WidgetOk:
    widget = await _load_live_widget(
        session, payload.public_key, origin=origin, referer=referer
    )
    _check_ip_rate(request, widget, "lead")
    _check_rate(widget, payload.visitor_id)
    if not (payload.email or payload.phone):
        raise HTTPException(422, "Provide at least an email or phone.")

    # Rejected requests must not create or enrich a lead, so the token is
    # checked before any write.
    ws = await _authorized_visitor_session(
        session, widget, payload.visitor_id, _presented_token(request)
    )
    conversation_id = ws.conversation_id
    if ws.conversation_id is not None:
        conv = await session.get(Conversation, ws.conversation_id)
        if conv is not None:
            conv.customer_name = payload.name or conv.customer_name
            conv.customer_email = payload.email or conv.customer_email
            conv.customer_phone = payload.phone or conv.customer_phone
            conv.status = ConversationStatus.qualified

    # Enrich the conversation's lead with the submitted contact details (or
    # create one if the visitor never chatted first). Deduped on the
    # conversation so we never end up with two leads for one visitor.
    lead = await lead_service.upsert_conversation_lead(
        session,
        organization_id=widget.organization_id,
        project_id=widget.project_id,
        conversation_id=conversation_id,
        agent_id=widget.agent_id,
        widget_id=widget.id,
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        company=payload.company,
        message=payload.message,
        source="widget",
    )

    await widget_service.log_event(
        session,
        widget=widget,
        event=WidgetEventType.lead,
        session_id=ws.id,
        metadata={
            "name": payload.name,
            "email": payload.email,
            "phone": payload.phone,
            "company": payload.company,
            "message": (payload.message or "")[:500],
        },
    )
    await session.commit()
    # Announce after the commit, off the response path. The helper is an
    # honest no-op (logged) when mail is not configured.
    if lead is not None and getattr(lead, "id", None) is not None:
        background_tasks.add_task(notifications.notify_lead_captured_by_id, lead.id)
    return WidgetOk(detail="Lead captured.")


@router.post("/escalate", response_model=WidgetOk, summary="Escalate to a human")
async def widget_escalate(
    payload: WidgetEscalateRequest,
    request: Request,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> WidgetOk:
    widget = await _load_live_widget(
        session, payload.public_key, origin=origin, referer=referer
    )
    _check_ip_rate(request, widget, "escalate")
    _check_rate(widget, payload.visitor_id)
    ws = await _authorized_visitor_session(
        session, widget, payload.visitor_id, _presented_token(request)
    )
    ws.escalated = True
    if ws.conversation_id is not None:
        conv = await session.get(Conversation, ws.conversation_id)
        if conv is not None:
            conv.status = ConversationStatus.active
            conv.extra = {**(conv.extra or {}), "escalated": True}
    await widget_service.log_event(
        session,
        widget=widget,
        event=WidgetEventType.escalation,
        session_id=ws.id,
        metadata={
            "reason": (payload.reason or "")[:500],
            "name": payload.name,
            "email": payload.email,
        },
    )
    # The manual request joins the same queue as automatic handoffs, so the team
    # works one list whichever way the visitor reached a person.
    from app.services.project_scope import resolve_project_id

    project_id = await resolve_project_id(
        session, widget.organization_id, widget.project_id
    )
    await escalation_service.create_escalation(
        session,
        organization_id=widget.organization_id,
        project_id=project_id,
        channel="chat",
        question=(payload.reason or "").strip()
        or "Visitor asked to speak to a person.",
        conversation_id=ws.conversation_id,
        name=payload.name,
        email=payload.email,
    )
    await session.commit()
    return WidgetOk(detail="Escalation requested.")


@router.post("/feedback", response_model=WidgetOk, summary="Submit CSAT feedback")
async def widget_feedback(
    payload: WidgetFeedbackRequest,
    request: Request,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> WidgetOk:
    widget = await _load_live_widget(
        session, payload.public_key, origin=origin, referer=referer
    )
    _check_ip_rate(request, widget, "feedback")
    # Feedback is stored either way; it is linked to a visitor session only
    # when the caller proves it holds that session's token.
    ws = await _find_visitor_session(session, widget, payload.visitor_id)
    if ws is not None and not _session_token_matches(ws, _presented_token(request)):
        ws = None
    await widget_service.log_event(
        session,
        widget=widget,
        event=WidgetEventType.feedback,
        session_id=ws.id if ws else None,
        metadata={
            "rating": payload.rating,
            "comment": (payload.comment or "")[:500],
            "message_id": str(payload.message_id) if payload.message_id else None,
        },
    )
    await session.commit()
    return WidgetOk(detail="Thanks for the feedback.")


@router.post("/event", response_model=WidgetOk, summary="Record an analytics event")
async def widget_event(
    payload: WidgetEventRequest,
    request: Request,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> WidgetOk:
    widget = await _load_live_widget(
        session,
        payload.public_key,
        origin=origin,
        referer=referer,
        require_published=False,
    )
    _check_ip_rate(request, widget, "event")
    event = (
        payload.event
        if payload.event in WidgetEventType.ALL
        else WidgetEventType.opened
    )
    # Link the event to a session only with that visitor's token.
    ws = None
    if payload.session_id is not None and payload.visitor_id:
        candidate = await session.scalar(
            select(WidgetSession)
            .where(WidgetSession.id == payload.session_id)
            .where(WidgetSession.widget_id == widget.id)
            .where(WidgetSession.visitor_id == payload.visitor_id)
        )
        if candidate is not None and _session_token_matches(
            candidate, _presented_token(request)
        ):
            ws = candidate
    await widget_service.log_event(
        session,
        widget=widget,
        event=event,
        session_id=ws.id if ws else None,
        metadata=payload.metadata or {},
    )
    await session.commit()
    return WidgetOk()
