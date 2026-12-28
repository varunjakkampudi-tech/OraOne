"""Public widget API (R6) — unauthenticated, domain-restricted.

These endpoints back the embedded chat experience. They are reachable
without a logged-in user (visitors are anonymous), so every request is
guarded by:
* the widget's **public key** (required; unknown keys are 404),
* the widget's **published** status,
* an optional **domain allow-list** (Origin/Referer must match). This is a
  browser courtesy check only: Origin is client-controlled outside browsers,
  so it is never the authentication control,
* a per-**client IP** and per-widget rate limit (chat-start, chat, stream,
  lead, escalate, event, feedback), so rotating ``visitor_id`` values does not
  bypass throttling, plus the existing per-visitor message limit,
* a per-**visitor session token**: the server issues a random token when a
  visitor session is created and stores only its SHA-256 digest. Transcript,
  escalation and lead-update calls must present it in ``X-Widget-Session``,
* strict **input length** caps.

Answers are produced by the Enterprise RAG engine (R4), grounded in the
widget's knowledge base, and degrade to extractive answers when the AI
provider is offline.
"""

from __future__ import annotations
import uuid
from typing import Optional
from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Request,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.message import Message, MessageSender
from app.database.models.widget_event import WidgetEventType
from app.database.session import get_db
from app.schemas.widget import (
    WidgetPublicConfig,
    WidgetSessionRead,
    WidgetSessionStart,
)
from app.services import widget_service
from app.api.widgets.public_guards import (
    _MAX_CONTEXT_KEYS,
    _resolve_widget,
    _load_live_widget,
    _check_rate,
    _ip_rate_limit_per_min,
    _check_ip_rate,
    _hash_session_token,
    _session_token_matches,
    _presented_token,
    _sanitize_context,
    _effective_knowledge_base_ids,
    _find_visitor_session,
    _create_visitor_session,
    _refresh_visitor_session,
    _authorized_visitor_session,
    _chat_visitor_session,
    _SESSION_DENIED,
)
from app.api.widgets import public_actions, public_chat

public_router = APIRouter(prefix="/api/widget", tags=["widget-public"])
public_router.include_router(public_chat.router)
public_router.include_router(public_actions.router)

__all__ = [
    "_MAX_CONTEXT_KEYS",
    "_resolve_widget",
    "_load_live_widget",
    "_check_rate",
    "_ip_rate_limit_per_min",
    "_check_ip_rate",
    "_hash_session_token",
    "_session_token_matches",
    "_presented_token",
    "_sanitize_context",
    "_effective_knowledge_base_ids",
    "_find_visitor_session",
    "_create_visitor_session",
    "_refresh_visitor_session",
    "_authorized_visitor_session",
    "_chat_visitor_session",
    "_SESSION_DENIED",
    "public_router",
]


@public_router.get(
    "/config",
    response_model=WidgetPublicConfig,
    summary="Sanitized loader config (no secrets) by public key",
)
async def widget_config(
    key: str,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> WidgetPublicConfig:
    # Only a published widget has a public config. Draft/paused widgets are
    # indistinguishable from unknown keys here: the dashboard preview reads
    # the authenticated widget record, so nothing legitimate needs an
    # unpublished widget's branding/settings over this unauthenticated route.
    # Served through the short-TTL shared cache (see
    # widget_service.cached_public_config for the staleness bounds; the
    # chat/session endpoints still check the live widget row every call).
    resolved = await widget_service.cached_public_config(session, key)
    if resolved is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Widget not found.")
    config, domains = resolved
    host = widget_service.origin_host(origin, referer)
    if not widget_service.domain_allowed(
        domains, host, require_allow_list=widget_service.domains_required()
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This widget is not authorized for this domain.",
        )
    return WidgetPublicConfig(**config)


# ─────────────────── session ───────────────────


@public_router.post(
    "/session",
    response_model=WidgetSessionRead,
    summary="Start or restore a visitor session (persists conversation)",
)
async def start_session(
    payload: WidgetSessionStart,
    request: Request,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> WidgetSessionRead:
    widget = await _load_live_widget(
        session, payload.public_key, origin=origin, referer=referer
    )
    _check_ip_rate(request, widget, "session")
    requested_id = (payload.visitor_id or "").strip()[:80]
    existing = (
        await _find_visitor_session(session, widget, requested_id)
        if requested_id
        else None
    )
    session_token: Optional[str] = None
    if existing is not None and _session_token_matches(
        existing, _presented_token(request)
    ):
        # Restore the caller's own visitor: transcript is returned below.
        ws = existing
        _refresh_visitor_session(ws, payload.user_context)
    else:
        # Unknown, legacy, or unauthenticated visitor ids never reveal a
        # transcript; a fresh visitor is started instead.
        visitor_id = (
            requested_id
            if existing is None and requested_id
            else f"v_{uuid.uuid4().hex[:16]}"
        )
        ws, session_token = await _create_visitor_session(
            session,
            widget,
            visitor_id=visitor_id,
            user_context=payload.user_context,
            referer=referer,
            user_agent=request.headers.get("user-agent"),
        )
    await widget_service.log_event(
        session, widget=widget, event=WidgetEventType.loaded, session_id=ws.id
    )

    # Restore prior transcript if a conversation is attached.
    messages: list[dict] = []
    if session_token is None and ws.conversation_id is not None:
        rows = (
            await session.scalars(
                select(Message)
                .where(Message.conversation_id == ws.conversation_id)
                .order_by(Message.created_at.asc())
                .limit(100)
            )
        ).all()
        messages = [
            {
                "id": str(m.id) if getattr(m, "id", None) is not None else None,
                "role": "assistant" if m.sender == MessageSender.agent else "user",
                "content": m.message,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                # Citations stored with the reply, so a restored transcript
                # shows the same sources the live answer carried.
                "sources": (m.metadata_ or {}).get("sources") or []
                if m.sender == MessageSender.agent
                else [],
            }
            for m in rows
            if m.sender in (MessageSender.agent, MessageSender.customer)
        ]

    await session.commit()
    return WidgetSessionRead(
        session_id=ws.id,
        visitor_id=ws.visitor_id,
        conversation_id=ws.conversation_id,
        messages=messages,
        session_token=session_token,
    )


@public_router.get(
    "/messages",
    summary="Poll the visitor transcript (human replies included)",
)
async def widget_messages(
    key: str,
    visitor_id: str,
    request: Request,
    origin: Optional[str] = Header(default=None),
    referer: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """Return the authorised visitor's transcript for live polling.

    The loader polls this while the panel is open so a human reply from
    the Studio inbox reaches the visitor without a page reload. The
    session token is required exactly as for lead/escalate: an unknown
    or unauthenticated visitor id reveals nothing.
    """
    widget = await _load_live_widget(session, key, origin=origin, referer=referer)
    _check_ip_rate(request, widget, "messages")
    ws = await _authorized_visitor_session(
        session, widget, visitor_id, _presented_token(request)
    )
    messages: list[dict] = []
    if ws.conversation_id is not None:
        rows = (
            await session.scalars(
                select(Message)
                .where(Message.conversation_id == ws.conversation_id)
                .order_by(Message.created_at.asc())
                .limit(100)
            )
        ).all()
        messages = [
            {
                "id": str(m.id) if getattr(m, "id", None) is not None else None,
                "role": "assistant" if m.sender == MessageSender.agent else "user",
                "content": m.message,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "sources": (m.metadata_ or {}).get("sources") or []
                if m.sender == MessageSender.agent
                else [],
            }
            for m in rows
            if m.sender in (MessageSender.agent, MessageSender.customer)
        ]
    return {"conversation_id": ws.conversation_id, "messages": messages}
