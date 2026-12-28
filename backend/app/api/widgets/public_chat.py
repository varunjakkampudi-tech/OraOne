"""Public widget chat and streaming endpoints."""

from __future__ import annotations
import asyncio
import json
from typing import Optional
from fastapi import (
    Depends,
    Header,
    HTTPException,
    Request,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.database.models.conversation import (
    Conversation,
    ConversationChannel,
    ConversationStatus,
)
from app.database.models.message import Message, MessageSender
from app.database.models.agent import Agent, AgentStatus
from app.database.models.widget import Widget
from app.database.models.widget_event import WidgetEventType
from app.database.models.widget_session import WidgetSession
from app.database.session import get_db
from app.schemas.widget import (
    WidgetChatRequest,
    WidgetChatResponse,
    WidgetChatSource,
)
from app.services import assistant_profiles
from app.services import widget_service
from app.services import escalation_service
from app.services import lead_service
from fastapi import APIRouter

from app.services import visitor_service
from app.core.model_catalogue import cost_metadata_from_result
from app.services.rag_answer import answer_query
from app.api.widgets.public_guards import (
    _load_live_widget,
    _check_rate,
    _check_ip_rate,
    _presented_token,
    _effective_knowledge_base_ids,
    _chat_visitor_session,
)

router = APIRouter(tags=["widget-public"])

# Shown to visitors when a widget is live but its agent is paused/draft/
# archived. The model is never invoked in this case.
_AGENT_UNAVAILABLE_MESSAGE = (
    "This AI assistant is temporarily unavailable. Please check back soon."
)


async def _persist_and_answer(
    session: AsyncSession,
    widget: Widget,
    ws: WidgetSession,
    text: str,
    *,
    ws_is_new: bool = False,
) -> dict:
    """Persist the user message, run RAG, persist the answer. Returns payload."""
    agent_id = await widget_service.resolve_agent_id(session, widget)

    # Cloud-service behaviour: a widget can stay published while its agent is
    # paused. In that case reply with a friendly notice and never call the
    # model.
    agent_persona: Optional[str] = None
    agent_model: Optional[str] = None
    agent_profile: Optional[str] = None
    agent_contact: Optional[str] = None
    agent_row: Optional[Agent] = None
    if agent_id is not None:
        agent_row = await session.scalar(
            select(Agent)
            .options(selectinload(Agent.config))
            .where(Agent.id == agent_id)
        )
        if agent_row is not None:
            if agent_row.status != AgentStatus.active:
                return {
                    "answer": _AGENT_UNAVAILABLE_MESSAGE,
                    "sources": [],
                    "confidence": 0.0,
                    "related_questions": [],
                    "grounded": False,
                    "generated": False,
                    "conversation_id": ws.conversation_id,
                    "message_id": None,
                }
            cfg = agent_row.config
            agent_persona = cfg.system_prompt if cfg else None
            agent_model = agent_row.model
            cfg_extras = cfg.config if cfg else None
            agent_profile = assistant_profiles.resolve_profile(cfg_extras, "chat")
            agent_contact = assistant_profiles.contact_hint(cfg_extras)

    # Per-widget daily AI cap (denial-of-wallet): refuse before persisting
    # anything or calling the model once today's allowance is used. The
    # check runs after the agent-availability check so a paused agent does
    # not burn the day's allowance on replies that never reach the model.
    # The window is the UTC calendar day; Retry-After says when it resets.
    if not await widget_service.reserve_widget_daily_message(session, widget):
        if ws_is_new:
            # The reservation commits, which would otherwise leave a visitor
            # session whose token the caller never received — locking that
            # visitor id out. Remove the just-created session so the caller
            # can start cleanly once the cap resets.
            await session.delete(ws)
            await session.commit()
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "This assistant has reached its daily message limit. "
            "Please try again tomorrow or contact the business directly.",
            headers={
                "Retry-After": str(widget_service.seconds_until_daily_cap_reset())
            },
        )

    conversation: Optional[Conversation] = None
    conversation_is_new = False
    if agent_id is not None:
        if ws.conversation_id is not None:
            conversation = await session.get(Conversation, ws.conversation_id)
        if conversation is None:
            conversation = Conversation(
                organization_id=widget.organization_id,
                project_id=widget.project_id,
                agent_id=agent_id,
                channel=ConversationChannel.chat,
                status=ConversationStatus.active,
                title=(text[:60] or "Widget chat"),
                started_at=widget_service.now_utc(),
                customer_name=(ws.user_context or {}).get("name"),
                customer_email=(ws.user_context or {}).get("email"),
                extra={"source": "widget", "widget_id": str(widget.id)},
            )
            session.add(conversation)
            await session.flush()
            ws.conversation_id = conversation.id
            conversation_is_new = True

    # Unified cross-channel identity: recognise this visitor, fold in any
    # new identity/context, and prime the answer with what we already know.
    from app.services.project_scope import resolve_project_id

    project_id = await resolve_project_id(
        session, widget.organization_id, widget.project_id
    )
    digest: Optional[str] = None
    profile = None
    if conversation is not None:
        ctx = ws.user_context or {}
        profile = await visitor_service.upsert_profile(
            session,
            organization_id=widget.organization_id,
            project_id=project_id,
            # Namespaced by widget: the same visitor id on two widgets is two visitors.
            visitor_key=f"{widget.id}:{ws.visitor_id}",
            channel="chat",
            name=ctx.get("name"),
            email=ctx.get("email"),
            phone=ctx.get("phone"),
            context=ctx,
        )
        visitor_service.link_conversation(profile, conversation, channel="chat")
        digest = visitor_service.build_memory_digest(profile, current_channel="chat")

    user_msg: Optional[Message] = None
    if conversation is not None:
        user_msg = Message(
            conversation_id=conversation.id,
            sender=MessageSender.customer,
            message=text,
        )
        session.add(user_msg)

    # Every visitor who starts a conversation becomes a lead — even one "just
    # checking" with no contact details — so the whole thread is captured in the
    # CRM. Only on the first message; a later lead-form submit enriches it.
    if conversation is not None and conversation_is_new:
        ctx = ws.user_context or {}
        await lead_service.upsert_conversation_lead(
            session,
            organization_id=widget.organization_id,
            project_id=widget.project_id,
            conversation_id=conversation.id,
            agent_id=agent_id,
            widget_id=widget.id,
            name=ctx.get("name"),
            email=ctx.get("email"),
            phone=ctx.get("phone"),
            intent=(text or "")[:255] or None,
            message=text,
            source="chat",
        )

    kb_ids = _effective_knowledge_base_ids(agent_row, widget)
    result = await answer_query(
        session,
        text,
        widget.organization_id,
        project_id=project_id,
        knowledge_base_ids=kb_ids,
        top_k=5,
        extra_context=digest,
        persona=agent_persona,
        model=agent_model,
        assistant_profile=agent_profile,
        business_contact=agent_contact,
    )
    handoff = bool(result.get("handoff"))
    if handoff:
        # Promise follow-up only when the visitor left a way to be reached.
        ctx_contact = ws.user_context or {}
        result["answer"] = escalation_service.handoff_reply(
            result.get("answer", ""),
            contact_known=escalation_service.has_contact(
                ctx_contact.get("email"), ctx_contact.get("phone")
            ),
        )

    # False when the reply is a fallback (no model produced it). Carried to the response and metadata.
    generated = bool(result.get("generated", False))
    sources = [
        WidgetChatSource(
            type=s.get("type", "document"),
            title=s.get("title") or s.get("document"),
            url=s.get("url"),
            page=s.get("page"),
            score=s.get("score"),
        ).model_dump()
        for s in (result.get("sources") or [])
    ]
    answer_msg: Optional[Message] = None
    if conversation is not None:
        answer_msg = Message(
            conversation_id=conversation.id,
            sender=MessageSender.agent,
            message=result["answer"],
            token_count=int(result.get("total_tokens") or 0) or None,
            metadata_={
                "grounded": result.get("grounded"),
                "confidence": result.get("confidence"),
                "model": result.get("model"),
                "generated": generated,
                "handoff": handoff,
                "prompt_tokens": int(result.get("prompt_tokens") or 0),
                "completion_tokens": int(result.get("completion_tokens") or 0),
                "total_tokens": int(result.get("total_tokens") or 0),
                **cost_metadata_from_result(result),
                # Persisted so the inbox/history shows the citations the
                # visitor was given, not just the live response.
                "sources": sources,
            },
        )
        session.add(answer_msg)
        conversation.last_message_at = widget_service.now_utc()
        if handoff:
            # No supporting passage: the question goes to the team as a lead note.
            ctx = ws.user_context or {}
            await lead_service.upsert_conversation_lead(
                session,
                organization_id=widget.organization_id,
                project_id=widget.project_id,
                conversation_id=conversation.id,
                agent_id=agent_id,
                widget_id=widget.id,
                name=ctx.get("name"),
                email=ctx.get("email"),
                phone=ctx.get("phone"),
                intent=(text or "")[:255] or None,
                message=text,
                source="chat",
            )
            await escalation_service.create_escalation(
                session,
                organization_id=widget.organization_id,
                project_id=project_id,
                channel="chat",
                question=text or "",
                conversation_id=conversation.id,
                name=ctx.get("name"),
                email=ctx.get("email"),
                phone=ctx.get("phone"),
            )

    if profile is not None:
        visitor_service.append_memory(profile, channel="chat", role="user", text=text)
        visitor_service.append_memory(
            profile, channel="chat", role="assistant", text=result.get("answer", "")
        )

    ws.message_count = (ws.message_count or 0) + 1
    ws.last_active_at = widget_service.now_utc()

    await widget_service.log_event(
        session,
        widget=widget,
        event=WidgetEventType.message,
        session_id=ws.id,
        metadata={"q": text[:200]},
    )
    await widget_service.log_event(
        session,
        widget=widget,
        event=WidgetEventType.answer,
        session_id=ws.id,
        metadata={
            "grounded": result.get("grounded"),
            "confidence": result.get("confidence"),
        },
    )

    await session.flush()
    return {
        "answer": result["answer"],
        "sources": sources,
        "confidence": result.get("confidence", 0.0),
        "related_questions": result.get("related_questions", []),
        "grounded": result.get("grounded", False),
        "generated": generated,
        "conversation_id": ws.conversation_id,
        "message_id": answer_msg.id if answer_msg is not None else None,
    }


@router.post(
    "/chat",
    response_model=WidgetChatResponse,
    summary="Send a message; get a grounded AI answer",
)
async def widget_chat(
    payload: WidgetChatRequest,
    request: Request,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> WidgetChatResponse:
    widget = await _load_live_widget(
        session, payload.public_key, origin=origin, referer=referer
    )
    _check_ip_rate(request, widget, "chat")
    _check_rate(widget, payload.visitor_id)
    text = payload.message.strip()
    if not text:
        raise HTTPException(422, "Message is empty.")

    ws, session_token = await _chat_visitor_session(
        session,
        widget,
        visitor_id=payload.visitor_id,
        user_context=payload.user_context,
        presented=_presented_token(request),
        referer=referer,
        user_agent=request.headers.get("user-agent"),
    )
    out = await _persist_and_answer(
        session, widget, ws, text, ws_is_new=session_token is not None
    )
    await session.commit()
    return WidgetChatResponse(
        answer=out["answer"],
        sources=[WidgetChatSource(**s) for s in out["sources"]],
        confidence=out["confidence"],
        related_questions=out["related_questions"],
        grounded=out["grounded"],
        generated=out.get("generated", False),
        session_id=ws.id,
        conversation_id=out["conversation_id"],
        message_id=out["message_id"],
        session_token=session_token,
    )


@router.post(
    "/stream",
    summary="Send a message; stream the grounded AI answer over SSE",
)
async def widget_stream(
    payload: WidgetChatRequest,
    request: Request,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
):
    widget = await _load_live_widget(
        session, payload.public_key, origin=origin, referer=referer
    )
    _check_ip_rate(request, widget, "stream")
    _check_rate(widget, payload.visitor_id)
    text = payload.message.strip()
    if not text:
        raise HTTPException(422, "Message is empty.")

    ws, session_token = await _chat_visitor_session(
        session,
        widget,
        visitor_id=payload.visitor_id,
        user_context=payload.user_context,
        presented=_presented_token(request),
        referer=referer,
        user_agent=request.headers.get("user-agent"),
    )
    out = await _persist_and_answer(
        session, widget, ws, text, ws_is_new=session_token is not None
    )
    await session.commit()

    async def event_stream():
        # Emit a 'meta' frame, then the answer in word chunks, then 'done'.
        # The session token is included only when this request created the session.
        meta = {"type": "meta", "session_id": str(ws.id)}
        if session_token is not None:
            meta["session_token"] = session_token
        yield f"data: {json.dumps(meta)}\n\n"
        words = out["answer"].split(" ")
        buf = ""
        for i, w in enumerate(words):
            buf += (" " if buf else "") + w
            if i % 4 == 0 or i == len(words) - 1:
                yield f"data: {json.dumps({'type': 'delta', 'text': buf})}\n\n"
                buf = ""
                await asyncio.sleep(0.02)
        done = {
            "type": "done",
            "answer": out["answer"],
            "sources": out["sources"],
            "confidence": out["confidence"],
            "related_questions": out["related_questions"],
            "grounded": out["grounded"],
            "generated": out.get("generated", False),
            "conversation_id": str(out["conversation_id"])
            if out["conversation_id"]
            else None,
            "message_id": str(out["message_id"]) if out["message_id"] else None,
        }
        yield f"data: {json.dumps(done)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ─────────────────── lead / escalate / feedback / event ───────────────────
