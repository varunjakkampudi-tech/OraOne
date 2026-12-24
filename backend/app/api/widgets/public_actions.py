"""Public widget lead, escalation, feedback and event endpoints."""

from __future__ import annotations
import uuid
from typing import Optional
from fastapi import (
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Request,
    Response,
)
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.log_redaction import scrub_text
from app.database.models.conversation import (
    Conversation,
    ConversationStatus,
)
from app.database.models.escalation import Escalation, EscalationStatus
from app.database.models.lead import Lead, LeadStatus
from app.database.models.widget import Widget
from app.database.models.widget_event import WidgetEvent, WidgetEventType
from app.database.models.widget_session import WidgetSession
from app.database.session import get_db
from app.schemas.booking_requests import (
    WidgetBookingCancelRequest,
    WidgetBookingRequest,
    WidgetBookingResponse,
)
from app.schemas.widget import (
    WidgetEscalateRequest,
    WidgetEventRequest,
    WidgetFeedbackRequest,
    WidgetLeadRequest,
    WidgetOk,
)
from app.services import widget_service
from app.services import booking_request_service
from app.services.audit import audit
from app.services import escalation_service
from app.services import lead_service
from app.services import notifications
from app.services.visitor_service import normalize_email, normalize_phone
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


async def _existing_widget_lead(
    session: AsyncSession,
    widget: Widget,
    ws: WidgetSession,
    payload: WidgetLeadRequest,
) -> Optional[Lead]:
    """The lead this visitor already captured, if any.

    With a conversation the lead is deduped on it. Without one (the visitor
    submitted the form before ever chatting) there is no conversation to
    dedupe on, so the lead created for this visitor session is stamped with
    the session id in ``extra`` and matched on that. Leads captured before
    the stamp existed are matched on widget + submitted contact details.
    """
    base = (
        select(Lead)
        .where(Lead.organization_id == widget.organization_id)
        .where(Lead.deleted_at.is_(None))
        .order_by(Lead.created_at.desc())
        .limit(1)
    )
    if ws.conversation_id is not None:
        return await session.scalar(
            base.where(Lead.conversation_id == ws.conversation_id)
        )
    # A won/lost lead is closed history: a new submission is a new enquiry.
    open_lead = Lead.status.notin_([LeadStatus.won, LeadStatus.lost])
    stamped = await session.scalar(
        base.where(Lead.widget_id == widget.id)
        .where(Lead.conversation_id.is_(None))
        .where(open_lead)
        .where(Lead.extra["widget_session_id"].astext == str(ws.id))
    )
    if stamped is not None:
        return stamped
    contact = []
    if payload.email:
        contact.append(func.lower(Lead.email) == payload.email.strip().lower())
    if payload.phone:
        phones = {payload.phone.strip(), normalize_phone(payload.phone)}
        contact.append(Lead.phone.in_([p for p in phones if p]))
    if not contact:
        return None
    return await session.scalar(
        base.where(Lead.widget_id == widget.id)
        .where(Lead.conversation_id.is_(None))
        .where(Lead.source == "widget")
        .where(open_lead)
        .where(or_(*contact))
    )


def _enrich_session_lead(
    lead: Lead, ws: WidgetSession, payload: WidgetLeadRequest
) -> None:
    """Fold a repeat form submission into the existing lead, in place."""
    if payload.name and not lead.name:
        lead.name = payload.name
    if payload.email and not lead.email:
        lead.email = payload.email
    if payload.phone and not lead.phone:
        lead.phone = payload.phone
    if payload.company and not lead.company:
        lead.company = payload.company
    if payload.message and not lead.message:
        lead.message = payload.message
    lead.extra = {**(lead.extra or {}), "widget_session_id": str(ws.id)}
    new_score, new_temp = lead_service.score_lead(
        email=lead.email,
        phone=lead.phone,
        company=lead.company,
        intent=lead.intent,
        message=payload.message or lead.message,
    )
    if new_score >= (lead.score or 0):
        lead.score = new_score
        lead.temperature = new_temp


async def _open_session_escalation(
    session: AsyncSession,
    widget: Widget,
    ws: WidgetSession,
    *,
    project_id: uuid.UUID,
    email: Optional[str],
    was_escalated: bool,
) -> Optional[Escalation]:
    """The open escalation this visitor session already raised, if any.

    Escalations carry no session column, so the escalation event logged for
    the session records the escalation id and a repeat request resolves it
    from there. A resolved item returns None so a fresh request is raised.
    Sessions escalated before the id was recorded fall back to the open
    item for the same project and contact email.
    """
    event = await session.scalar(
        select(WidgetEvent)
        .where(WidgetEvent.widget_id == widget.id)
        .where(WidgetEvent.session_id == ws.id)
        .where(WidgetEvent.event == WidgetEventType.escalation)
        .order_by(WidgetEvent.created_at.desc())
        .limit(1)
    )
    raw_id = (getattr(event, "event_metadata", None) or {}).get("escalation_id")
    if raw_id:
        try:
            escalation_id = uuid.UUID(str(raw_id))
        except (TypeError, ValueError):
            escalation_id = None
        if escalation_id is not None:
            existing = await session.get(Escalation, escalation_id)
            if (
                existing is not None
                and existing.organization_id == widget.organization_id
                and existing.project_id == project_id
                and existing.conversation_id is None
            ):
                if existing.status == EscalationStatus.resolved:
                    return None
                return existing
    contact_email = normalize_email(email)
    if was_escalated and contact_email:
        return await session.scalar(
            select(Escalation)
            .where(Escalation.organization_id == widget.organization_id)
            .where(Escalation.project_id == project_id)
            .where(Escalation.conversation_id.is_(None))
            .where(Escalation.contact_email == contact_email)
            .where(Escalation.status != EscalationStatus.resolved)
            .order_by(Escalation.created_at.desc())
            .limit(1)
        )
    return None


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
    ws.last_active_at = widget_service.now_utc()
    conversation_id = ws.conversation_id
    if ws.conversation_id is not None:
        conv = await session.get(Conversation, ws.conversation_id)
        if conv is not None:
            conv.customer_name = payload.name or conv.customer_name
            conv.customer_email = payload.email or conv.customer_email
            conv.customer_phone = payload.phone or conv.customer_phone
            conv.status = ConversationStatus.qualified

    # Enrich the visitor's lead with the submitted contact details (or
    # create one if this is the first submission). Deduped on the
    # conversation when there is one, and on the visitor session when the
    # visitor never chatted first, so repeat submissions never create a
    # second lead — or a second owner notification — for one visitor.
    existing_lead = await _existing_widget_lead(session, widget, ws, payload)
    is_new_lead = existing_lead is None
    if existing_lead is not None and conversation_id is None:
        _enrich_session_lead(existing_lead, ws, payload)
        lead = existing_lead
        await session.flush()
    else:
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
        if lead is not None and conversation_id is None:
            # Stamp the session so the next submission dedupes on it even
            # if the visitor edits their contact details.
            lead.extra = {**(lead.extra or {}), "widget_session_id": str(ws.id)}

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
            "lead_id": str(lead.id) if getattr(lead, "id", None) else None,
            "deduped": not is_new_lead,
        },
    )
    await session.commit()
    # Announce after the commit, off the response path, and only for a
    # newly captured lead. The helper is an honest no-op (logged) when
    # mail is not configured.
    if is_new_lead and lead is not None and getattr(lead, "id", None) is not None:
        background_tasks.add_task(notifications.notify_lead_captured_by_id, lead.id)
    return WidgetOk(detail="Lead captured.")


@router.post(
    "/booking-request",
    response_model=WidgetBookingResponse,
    summary="Request a booking (the business confirms separately)",
)
async def widget_booking_request(
    payload: WidgetBookingRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> WidgetBookingResponse:
    """Capture a booking request for the widget's organization/project.

    The request is stored as ``requested`` — this endpoint never confirms
    a booking. Only the team can confirm it, through
    ``PATCH /api/booking-requests/{id}``. Repeat submissions of the same
    live request return the existing row (200, ``deduped=true``) instead
    of creating a second one; a first submission returns 201.
    """
    widget = await _load_live_widget(
        session, payload.public_key, origin=origin, referer=referer
    )
    _check_ip_rate(request, widget, "booking-request")
    _check_rate(widget, payload.visitor_id)
    # Rejected requests must not create anything, so the token is checked
    # before any write, exactly like lead capture.
    ws = await _authorized_visitor_session(
        session, widget, payload.visitor_id, _presented_token(request)
    )
    ws.last_active_at = widget_service.now_utc()

    from app.services.project_scope import ProjectScopeError, resolve_project_id

    try:
        project_id = await resolve_project_id(
            session, widget.organization_id, widget.project_id
        )
    except ProjectScopeError:
        raise HTTPException(
            503, "Booking requests are not available for this business yet."
        ) from None

    # Link the visitor's lead when one already exists, so the team sees
    # the request beside the enquiry that produced it.
    lead_id = None
    lead_query = (
        select(Lead.id)
        .where(Lead.organization_id == widget.organization_id)
        .where(Lead.deleted_at.is_(None))
        .order_by(Lead.created_at.desc())
        .limit(1)
    )
    if ws.conversation_id is not None:
        lead_id = await session.scalar(
            lead_query.where(Lead.conversation_id == ws.conversation_id)
        )
        conv = await session.get(Conversation, ws.conversation_id)
        if conv is not None:
            conv.customer_name = conv.customer_name or payload.name
            conv.customer_email = conv.customer_email or payload.email
            conv.customer_phone = conv.customer_phone or payload.phone
    if lead_id is None:
        lead_id = await session.scalar(
            lead_query.where(Lead.widget_session_id == ws.id)
        )

    try:
        row, created = await booking_request_service.create_booking_request(
            session,
            organization_id=widget.organization_id,
            project_id=project_id,
            service_name=payload.service,
            preferred_at=payload.preferred_at,
            preferred_text=payload.preferred_text,
            contact_name=payload.name,
            contact_email=payload.email,
            contact_phone=payload.phone,
            notes=payload.notes,
            widget_id=widget.id,
            widget_session_id=ws.id,
            conversation_id=ws.conversation_id,
            lead_id=lead_id,
            idempotency_key=payload.idempotency_key,
            source="widget",
        )
    except booking_request_service.BookingRequestConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except booking_request_service.BookingRequestError as exc:
        raise HTTPException(422, str(exc)) from exc

    await widget_service.log_event(
        session,
        widget=widget,
        event=WidgetEventType.booking,
        session_id=ws.id,
        metadata={
            "booking_request_id": str(row.id),
            "status": row.status,
            "deduped": not created,
        },
    )
    await session.commit()
    # Announce after the commit, off the response path, and only for a
    # newly created request: a deduped repeat never re-emails the team.
    # The helper is an honest no-op (logged) when mail is not configured,
    # and its failure can never break the visitor's submission.
    if created:
        background_tasks.add_task(
            notifications.notify_booking_request_created_by_id, row.id
        )
    response.status_code = 201 if created else 200
    return WidgetBookingResponse(
        booking_request_id=row.id,
        status=row.status,
        deduped=not created,
        service=row.service_name,
        preferred_at=row.preferred_at,
        preferred_text=row.preferred_text,
        scheduled_at=row.scheduled_at,
        detail=booking_request_service.status_detail(row.status),
    )


@router.post(
    "/booking-request/{booking_request_id}/cancel",
    response_model=WidgetBookingResponse,
    summary="Cancel your own booking request (before it is confirmed)",
)
async def widget_booking_request_cancel(
    booking_request_id: uuid.UUID,
    payload: WidgetBookingCancelRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> WidgetBookingResponse:
    """Cancel the visitor's own still-requested booking.

    Same guards as creating a request: live widget, domain check, rate
    limits, and the visitor session token. Only a booking created by
    this exact visitor session can be cancelled; another visitor's
    booking is indistinguishable from a missing one (404). A confirmed
    booking cannot be cancelled here (409) — the visitor is told to
    contact the business. Repeating a cancel is idempotent: 200 with
    ``already_cancelled=true`` and no second owner notification.
    """
    widget = await _load_live_widget(
        session, payload.public_key, origin=origin, referer=referer
    )
    _check_ip_rate(request, widget, "booking-request-cancel")
    _check_rate(widget, payload.visitor_id)
    ws = await _authorized_visitor_session(
        session, widget, payload.visitor_id, _presented_token(request)
    )
    ws.last_active_at = widget_service.now_utc()

    from app.services.project_scope import ProjectScopeError, resolve_project_id

    try:
        project_id = await resolve_project_id(
            session, widget.organization_id, widget.project_id
        )
    except ProjectScopeError:
        raise HTTPException(
            503, "Booking requests are not available for this business yet."
        ) from None

    try:
        row, changed = await booking_request_service.cancel_booking_request_by_visitor(
            session,
            organization_id=widget.organization_id,
            project_id=project_id,
            widget_id=widget.id,
            widget_session_id=ws.id,
            booking_request_id=booking_request_id,
        )
    except booking_request_service.BookingRequestNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except booking_request_service.BookingRequestConflict as exc:
        raise HTTPException(409, str(exc)) from exc

    if changed:
        await widget_service.log_event(
            session,
            widget=widget,
            event=WidgetEventType.booking,
            session_id=ws.id,
            metadata={
                "booking_request_id": str(row.id),
                "status": row.status,
                "visitor_cancelled": True,
            },
        )
    await session.commit()
    if changed:
        # Announce after the commit, off the response path. The helper
        # is an honest no-op (logged) when mail is not configured, and
        # its failure can never undo the cancellation.
        background_tasks.add_task(
            notifications.notify_booking_request_status_changed_by_id,
            row.id,
            previous_status="requested",
            new_status=row.status,
            changed_at=row.status_changed_at,
            scheduled_at=row.scheduled_at,
            actor_user_id=None,
            changed_by_visitor=True,
        )
        audit(
            "update",
            resource="booking_request",
            organization_id=str(widget.organization_id),
            user_id=None,
            meta={
                "booking_request_id": str(row.id),
                "from_status": "requested",
                "to_status": row.status,
                "actor": "visitor",
                "widget_session_id": str(ws.id),
            },
        )
    return WidgetBookingResponse(
        booking_request_id=row.id,
        status=row.status,
        deduped=False,
        already_cancelled=not changed,
        service=row.service_name,
        preferred_at=row.preferred_at,
        preferred_text=row.preferred_text,
        scheduled_at=row.scheduled_at,
        detail=(
            "This booking request was already cancelled."
            if not changed
            else "Your booking request has been cancelled."
        ),
    )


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
    ws.last_active_at = widget_service.now_utc()
    was_escalated = bool(ws.escalated)
    ws.escalated = True
    if ws.conversation_id is not None:
        conv = await session.get(Conversation, ws.conversation_id)
        if conv is not None:
            conv.status = ConversationStatus.active
            conv.extra = {**(conv.extra or {}), "escalated": True}
    # The manual request joins the same queue as automatic handoffs, so the team
    # works one list whichever way the visitor reached a person.
    from app.services.project_scope import resolve_project_id

    project_id = await resolve_project_id(
        session, widget.organization_id, widget.project_id
    )
    question = (payload.reason or "").strip() or "Visitor asked to speak to a person."
    # With a conversation, create_escalation dedupes on it. Without one, a
    # repeat request refreshes this session's open item instead of adding
    # a second queue entry for the same visitor.
    existing = None
    if ws.conversation_id is None:
        existing = await _open_session_escalation(
            session,
            widget,
            ws,
            project_id=project_id,
            email=payload.email,
            was_escalated=was_escalated,
        )
    if existing is not None:
        existing.question = scrub_text(
            question, limit=escalation_service.QUESTION_CHARS
        )
        existing.contact_name = (payload.name or "").strip()[
            :160
        ] or existing.contact_name
        existing.contact_email = (
            normalize_email(payload.email) or existing.contact_email
        )
        existing.has_contact = existing.has_contact or escalation_service.has_contact(
            payload.email, None
        )
        escalation = existing
        await session.flush()
    else:
        escalation = await escalation_service.create_escalation(
            session,
            organization_id=widget.organization_id,
            project_id=project_id,
            channel="chat",
            question=question,
            conversation_id=ws.conversation_id,
            name=payload.name,
            email=payload.email,
        )
    await widget_service.log_event(
        session,
        widget=widget,
        event=WidgetEventType.escalation,
        session_id=ws.id,
        metadata={
            "reason": (payload.reason or "")[:500],
            "name": payload.name,
            "email": payload.email,
            "escalation_id": str(escalation.id)
            if getattr(escalation, "id", None)
            else None,
            "deduped": existing is not None,
        },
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
