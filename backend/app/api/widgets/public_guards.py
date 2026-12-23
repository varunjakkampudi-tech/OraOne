"""Guards and visitor-session helpers for the public widget API."""

from __future__ import annotations
import hashlib
import hmac
import os
import secrets
import uuid
from typing import Optional
from fastapi import (
    APIRouter,
    HTTPException,
    Request,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.agent import Agent
from app.database.models.widget import Widget, WidgetStatus
from app.database.models.widget_session import WidgetSession
from app.database.rls import RLSContextError
from app.middleware.rate_limit import _client_ip
from app.services import widget_service


public_router = APIRouter(prefix="/api/widget", tags=["widget-public"])

_MAX_CONTEXT_KEYS = {
    "name",
    "email",
    "company",
    "plan",
    "language",
    "url",
    "page_title",
    "userId",
}


# ─────────────────── guards ───────────────────


async def _resolve_widget(session: AsyncSession, public_key: str) -> Optional[Widget]:
    """Resolve by public key, pinning the widget's tenant (RLS stage 3).

    ``get_widget_by_key`` stamps the resolved organization on the session;
    if that stamp cannot be applied, fail closed with 503 instead of
    serving the request unstamped.
    """
    try:
        return await widget_service.get_widget_by_key(session, public_key)
    except RLSContextError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Widget context could not be established. Please retry.",
        ) from None


async def _load_live_widget(
    session: AsyncSession,
    public_key: str,
    *,
    origin: Optional[str],
    referer: Optional[str],
    require_published: bool = True,
) -> Widget:
    """Resolve a live widget by its public key and apply the domain check.

    The public key is required and is the widget identifier. The domain check
    reads Origin/Referer, which only browsers set honestly: any other client
    can forge them. It is kept as a browser-side guard, not as authentication.
    Visitor data is protected by the per-visitor session token instead.
    """
    widget = await _resolve_widget(session, public_key)
    if widget is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Widget not found.")
    if require_published and widget.status != WidgetStatus.published:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Widget is not live.")
    domains = await widget_service.widget_domains(session, widget.id)
    host = widget_service.origin_host(origin, referer)
    if not widget_service.domain_allowed(
        domains, host, require_allow_list=widget_service.domains_required()
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This widget is not authorized for this domain.",
        )
    return widget


def _check_rate(widget: Widget, visitor_id: str) -> None:
    limit = int((widget.settings or {}).get("rate_limit_per_min", 20) or 20)
    if widget_service.rate_limited(
        f"{widget.public_key}:{visitor_id}", limit=limit, window_seconds=60
    ):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many messages — please slow down.",
        )


def _ip_rate_limit_per_min() -> int:
    try:
        return int(os.environ.get("WIDGET_IP_RATE_LIMIT_PER_MIN", "60"))
    except ValueError:
        return 60


def _check_ip_rate(request: Request, widget: Widget, route: str) -> None:
    """Throttle one client IP per widget key and route, independent of visitor_id.

    Visitor ids are client-chosen, so a per-visitor limit alone can be bypassed
    by rotating ids. The client IP honours TRUSTED_PROXY_IPS exactly like the
    global middleware. Call this before any write so rejected requests create
    nothing.
    """
    key = f"ip:{_client_ip(request)}:{widget.public_key}:{route}"
    if widget_service.rate_limited(
        key, limit=max(1, _ip_rate_limit_per_min()), window_seconds=60
    ):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests — please slow down.",
        )


# ─────────────────── visitor session tokens ───────────────────

# Header carrying the visitor session token on every public call after start.
SESSION_HEADER = "X-Widget-Session"
_SESSION_DENIED = "A valid widget session token is required."


def _hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _session_token_matches(ws: WidgetSession, presented: Optional[str]) -> bool:
    """True only for a live session whose token hashes to the stored digest.

    Rows without a digest (created before the token rollout) never match, so
    legacy visitors fail closed. An expired session never matches either:
    the token stops working after the idle lifetime in
    ``widget_service.widget_session_ttl`` (or once ``ended_at`` passes), on
    every route that checks it — restore, chat, lead, escalate, messages,
    feedback and event linking.
    """
    if not ws.session_token_hash or not presented:
        return False
    if not hmac.compare_digest(ws.session_token_hash, _hash_session_token(presented)):
        return False
    return not widget_service.widget_session_expired(ws)


def _presented_token(request: Request) -> Optional[str]:
    value = request.headers.get(SESSION_HEADER)
    return value.strip() if value and value.strip() else None


def _sanitize_context(ctx: dict) -> dict:
    if not isinstance(ctx, dict):
        return {}
    return {
        k: (str(v)[:300] if v is not None else None)
        for k, v in ctx.items()
        if k in _MAX_CONTEXT_KEYS
    }


def _effective_knowledge_base_ids(
    agent: Optional[Agent], widget: Widget
) -> Optional[list[uuid.UUID]]:
    """Resolve public-widget retrieval scope from agent and widget bindings.

    A public visitor never reaches every knowledge base by default. With no
    binding at all, the widget's own KB is used, or retrieval is empty until the
    owner binds one. Once an agent has an explicit binding, the widget can only
    narrow it. A mismatch or explicit empty binding fails closed as well.
    """
    widget_id = widget.knowledge_base_id
    cfg = agent.config if agent is not None else None
    config = cfg.config if cfg is not None else None
    if not isinstance(config, dict) or "knowledge_base_ids" not in config:
        return [widget_id] if widget_id else []

    raw = config.get("knowledge_base_ids")
    if not isinstance(raw, list):
        return []
    agent_ids: list[uuid.UUID] = []
    for value in raw:
        try:
            agent_ids.append(uuid.UUID(str(value)))
        except (TypeError, ValueError, AttributeError):
            return []

    if not widget_id:
        return agent_ids
    return [widget_id] if widget_id in agent_ids else []


# ─────────────────── config ───────────────────


async def _find_visitor_session(
    session: AsyncSession, widget: Widget, visitor_id: str
) -> Optional[WidgetSession]:
    return await session.scalar(
        select(WidgetSession)
        .where(WidgetSession.widget_id == widget.id)
        .where(WidgetSession.visitor_id == visitor_id)
        .order_by(WidgetSession.started_at.desc())
        .limit(1)
    )


async def _create_visitor_session(
    session: AsyncSession,
    widget: Widget,
    *,
    visitor_id: str,
    user_context: dict,
    referer: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> tuple[WidgetSession, str]:
    """Create a visitor session and return it with its token (shown once)."""
    token = secrets.token_urlsafe(32)
    # Expiry is anchored here: started_at/last_active_at are set explicitly
    # (aware UTC) so the idle lifetime always has a basis to measure from.
    started_at = widget_service.now_utc()
    ws = WidgetSession(
        widget_id=widget.id,
        organization_id=widget.organization_id,
        visitor_id=visitor_id,
        user_context=_sanitize_context(user_context),
        referer=(referer or "")[:2048] or None,
        user_agent=(user_agent or "")[:512] or None,
        started_at=started_at,
        last_active_at=started_at,
        session_token_hash=_hash_session_token(token),
    )
    session.add(ws)
    await session.flush()
    return ws, token


def _refresh_visitor_session(ws: WidgetSession, user_context: dict) -> None:
    if user_context:
        ws.user_context = {
            **(ws.user_context or {}),
            **_sanitize_context(user_context),
        }
    ws.last_active_at = widget_service.now_utc()


async def _authorized_visitor_session(
    session: AsyncSession, widget: Widget, visitor_id: str, presented: Optional[str]
) -> WidgetSession:
    """Return the visitor's session only when the caller holds its token.

    A missing visitor and a wrong token produce the same response, so the
    endpoint does not reveal which visitor ids exist.
    """
    ws = await _find_visitor_session(session, widget, visitor_id)
    if ws is None or not _session_token_matches(ws, presented):
        raise HTTPException(status.HTTP_403_FORBIDDEN, _SESSION_DENIED)
    return ws


async def _chat_visitor_session(
    session: AsyncSession,
    widget: Widget,
    *,
    visitor_id: str,
    user_context: dict,
    presented: Optional[str],
    referer: Optional[str],
    user_agent: Optional[str],
) -> tuple[WidgetSession, Optional[str]]:
    """Chat entry: a new visitor gets a token; an existing one must present it."""
    ws = await _find_visitor_session(session, widget, visitor_id)
    if ws is None:
        return await _create_visitor_session(
            session,
            widget,
            visitor_id=visitor_id,
            user_context=user_context,
            referer=referer,
            user_agent=user_agent,
        )
    if not _session_token_matches(ws, presented):
        raise HTTPException(status.HTTP_403_FORBIDDEN, _SESSION_DENIED)
    _refresh_visitor_session(ws, user_context)
    return ws, None
