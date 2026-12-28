"""Widget service helpers (R6).

Shared logic for the admin and public widget routers: domain
normalisation, embed snippet generation, public-config assembly, an
in-memory rate limiter, session resolution, and analytics event logging.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent, AgentStatus
from app.database.models.widget import Widget, WidgetStatus
from app.database.models.widget_domain import WidgetDomain
from app.database.models.webhook import WebhookEventType
from app.database.models.widget_event import WidgetEvent
from app.database.rls import RLSContext, scoped_rls_context, stamp_org_context
from app.services import webhook_outbox
from app.services.cache import get_shared_cache


def widget_cdn_base() -> str:
    return os.environ.get(
        "WIDGET_CDN_BASE", os.environ.get("FRONTEND_URL", "http://localhost:3000")
    ).rstrip("/")


def widget_api_base() -> str:
    """Public base URL of the backend API that embedded widgets call.

    Falls back to the CDN/frontend origin so a single reverse-proxied domain
    (where ``/api`` routes to the backend) works with no extra config.
    """
    base = (
        os.environ.get("WIDGET_API_BASE")
        or os.environ.get("BACKEND_PUBLIC_URL")
        or os.environ.get("PUBLIC_BACKEND_URL")
        or os.environ.get("BACKEND_URL")
        or widget_cdn_base()
    )
    return base.rstrip("/")


def normalize_domain(value: str) -> str:
    """Reduce a URL/host to a bare lowercase host (no scheme/port/path)."""
    if not value:
        return ""
    value = value.strip().lower()
    if "://" not in value:
        value = "//" + value
    host = urlparse(value).hostname or ""
    return host


def enqueue_widget_installed(
    session: AsyncSession, widget: Widget, *, prior_status: str
) -> None:
    """Queue ``widget.installed`` in the caller's transaction.

    Call after setting ``widget.status`` to published; fires only on
    the transition into published, so re-publishing a live widget and
    unpublishing never emit. The public embed key is not included.
    """
    if prior_status == WidgetStatus.published:
        return
    if widget.status != WidgetStatus.published:
        return
    webhook_outbox.enqueue(
        session,
        organization_id=widget.organization_id,
        event=WebhookEventType.WIDGET_INSTALLED,
        data={
            "widget_id": str(widget.id),
            "agent_id": str(widget.agent_id) if widget.agent_id else None,
            "status": WidgetStatus.published,
        },
    )


def build_embed_snippet(public_key: str) -> str:
    base = widget_cdn_base()
    api = widget_api_base()
    api_attr = f' data-api="{api}"' if api and api != base else ""
    return (
        f'<script src="{base}/widget.js" '
        f'data-widget-id="{public_key}"{api_attr} async></script>'
    )


def origin_host(origin: Optional[str], referer: Optional[str]) -> str:
    """Best host from the Origin header, falling back to Referer.

    NOT an authentication control. Origin and Referer are set by browsers, but
    any HTTP client can send arbitrary values. The check only keeps the widget
    on allowed sites in browsers. Public widget calls still require the widget
    public key, and visitor data requires the per-visitor session token.
    """
    return normalize_domain(origin or "") or normalize_domain(referer or "")


def domains_required() -> bool:
    """True unless explicitly in development, where an empty allow-list fails closed.

    Uses the canonical settings (unset ENVIRONMENT counts as production), so
    a deployment that forgets ENVIRONMENT never silently allows every origin.
    """
    from app.core.config import settings

    is_development = getattr(settings, "is_development", None)
    if is_development is None:
        return bool(settings.is_production)
    return not bool(is_development)


def domain_allowed(
    allowed: list[str], host: str, *, require_allow_list: bool = False
) -> bool:
    """Allow when host matches/sub-matches an allowed domain.

    An empty list means "unrestricted" only outside production-like settings.
    With ``require_allow_list`` (production), an empty list denies every host.

    Browser-side courtesy check only. ``host`` comes from a client-controlled
    Origin/Referer header and is not authentication (see ``origin_host``).
    """
    if not allowed:
        return not require_allow_list
    if not host:
        return False
    host = host.lower()
    for d in allowed:
        d = (d or "").lower().lstrip(".")
        if not d:
            continue
        if host == d or host.endswith("." + d):
            return True
    return False


def rate_limited(key: str, *, limit: int, window_seconds: int = 60) -> bool:
    """Return True if ``key`` has exceeded the shared fixed-window limit."""
    bucket = int(time.time() // window_seconds)
    cache = get_shared_cache("widget-ratelimit")
    cache_key = f"{key}:{bucket}"
    count = cache.increment(cache_key, ttl_seconds=window_seconds * 2)
    return count > max(1, limit)


async def get_widget_by_key(session: AsyncSession, public_key: str) -> Optional[Widget]:
    """Resolve a widget by public key and pin its tenant on the session.

    ``widgets`` is tenant-scoped under RLS, but a public visitor has no
    tenant pinned yet — the key *is* the resolution. The lookup therefore
    runs in a reason-logged scoped service context (restored/cleared on
    exit, so bypass never lingers), and the resolved widget's
    organization is stamped immediately afterwards: every later query in
    the request (domains, visitor sessions, conversations, leads) runs
    tenant-scoped. An unknown key leaves no context behind. A stamp
    failure raises :class:`~app.database.rls.RLSContextError`; callers
    fail closed (HTTP 503) rather than serving unstamped.
    """
    async with scoped_rls_context(
        session, RLSContext(service_bypass=True), reason="public_widget_resolution"
    ):
        widget = await session.scalar(
            select(Widget)
            .where(Widget.public_key == public_key)
            .where(Widget.deleted_at.is_(None))
        )
    if widget is not None:
        await stamp_org_context(session, organization_id=widget.organization_id)
    return widget


async def widget_domains(session: AsyncSession, widget_id: uuid.UUID) -> list[str]:
    rows = (
        await session.scalars(
            select(WidgetDomain.domain).where(WidgetDomain.widget_id == widget_id)
        )
    ).all()
    return list(rows)


async def resolve_agent_id(
    session: AsyncSession, widget: Widget
) -> Optional[uuid.UUID]:
    """Widget's agent, else the org's first active agent, else None."""
    if widget.agent_id is not None:
        return widget.agent_id
    return await session.scalar(
        select(Agent.id)
        .where(Agent.organization_id == widget.organization_id)
        .where(Agent.deleted_at.is_(None))
        .where(Agent.status == AgentStatus.active)
        .order_by(Agent.created_at.asc())
        .limit(1)
    )


async def log_event(
    session: AsyncSession,
    *,
    widget: Widget,
    event: str,
    session_id: Optional[uuid.UUID] = None,
    metadata: Optional[dict] = None,
) -> None:
    session.add(
        WidgetEvent(
            widget_id=widget.id,
            organization_id=widget.organization_id,
            session_id=session_id,
            event=event,
            event_metadata=metadata or {},
        )
    )


def public_config_dict(widget: Widget, domains: list[str]) -> dict:
    """Assemble the sanitized loader config (no secrets, no org internals)."""
    from app.schemas.widget import WidgetSettings, WidgetTheme

    theme = WidgetTheme(**(widget.theme or {}))
    settings = WidgetSettings(**(widget.settings or {}))
    return {
        "public_key": widget.public_key,
        "name": widget.name,
        "status": widget.status,
        "widget_type": widget.widget_type,
        "position": widget.position,
        "auth_mode": widget.auth_mode,
        "theme": theme,
        "settings": settings,
        "agent_name": settings.agent_name,
        "has_knowledge": widget.knowledge_base_id is not None,
    }


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# ─────────────────── public loader config cache ───────────────────
#
# The loader config is fetched on every page view of every site embedding
# the widget, and assembling it costs two database queries (widget by
# public key, then its domain allow-list). It is therefore cached in the
# shared cache (Redis when configured) under a key derived from a hash of
# the public key — one entry per widget, so tenants can never read each
# other's config — for a short TTL.
#
# Correctness bounds, deliberately:
# * Only *published* widgets are cached; unknown/draft/paused keys are
#   never negative-cached, so a newly published widget works immediately.
# * Staleness is bounded by the TTL (default 30s): a theme/settings/domain
#   edit, or pausing the widget, can be reflected in the *loader config*
#   up to one TTL late if no invalidation ran. Chat, session, lead and
#   escalation endpoints never use this cache — they re-check the live
#   widget row and domain allow-list in the database on every call, so a
#   paused widget cannot take messages from a stale config.
# * Cache failure fails OPEN to the database path (availability of a
#   public branding payload beats cache strictness); the failure is
#   counted in cache_operations_total{namespace="widget-config"}.
# * Hit/miss is measurable via that same metric. Set
#   WIDGET_PUBLIC_CONFIG_CACHE_TTL_SECONDS=0 to disable.
_log = logging.getLogger("app.widget_service")

PUBLIC_CONFIG_CACHE_NAMESPACE = "widget-config"
DEFAULT_PUBLIC_CONFIG_CACHE_TTL_SECONDS = 30


def public_config_cache_ttl() -> int:
    raw = os.environ.get("WIDGET_PUBLIC_CONFIG_CACHE_TTL_SECONDS", "")
    try:
        ttl = (
            int(raw)
            if str(raw).strip() != ""
            else (DEFAULT_PUBLIC_CONFIG_CACHE_TTL_SECONDS)
        )
    except (TypeError, ValueError):
        ttl = DEFAULT_PUBLIC_CONFIG_CACHE_TTL_SECONDS
    return max(0, min(ttl, 300))


def _public_config_cache_key(public_key: str) -> str:
    digest = hashlib.sha256((public_key or "").encode("utf-8")).hexdigest()
    return f"config:{digest}"


def invalidate_public_config(public_key: str) -> None:
    """Drop one widget's cached loader config (best-effort, never raises)."""
    try:
        get_shared_cache(PUBLIC_CONFIG_CACHE_NAMESPACE).delete(
            _public_config_cache_key(public_key)
        )
    except Exception:  # noqa: BLE001 — TTL is the backstop
        _log.warning("widget_config_cache_invalidate_failed", exc_info=True)


async def cached_public_config(
    session: AsyncSession, public_key: str
) -> Optional[tuple[dict, list[str]]]:
    """``(config, domains)`` for a published widget, else ``None``.

    Serves from the shared cache when possible and falls back to the
    database on a miss or any cache error. The returned config is the
    sanitized loader payload (plain JSON types, safe to cache).
    """
    ttl = public_config_cache_ttl()
    cache = None
    if ttl > 0:
        try:
            cache = get_shared_cache(PUBLIC_CONFIG_CACHE_NAMESPACE)
            cached = cache.get(_public_config_cache_key(public_key))
            if isinstance(cached, dict) and isinstance(cached.get("config"), dict):
                domains = cached.get("domains")
                return cached["config"], (
                    [str(d) for d in domains] if isinstance(domains, list) else []
                )
        except Exception:  # noqa: BLE001 — fail open to the database
            _log.warning("widget_config_cache_read_failed", exc_info=True)
            cache = None

    widget = await get_widget_by_key(session, public_key)
    if widget is None or widget.status != WidgetStatus.published:
        return None
    domains = await widget_domains(session, widget.id)
    config = public_config_dict(widget, domains)
    for field in ("theme", "settings"):
        value = config.get(field)
        model_dump = getattr(value, "model_dump", None)
        if callable(model_dump):
            config[field] = model_dump()
    if cache is not None:
        try:
            cache.set(
                _public_config_cache_key(public_key),
                {"config": config, "domains": domains},
                ttl_seconds=ttl,
            )
        except Exception:  # noqa: BLE001 — a failed fill must not fail the read
            _log.warning("widget_config_cache_write_failed", exc_info=True)
    return config, domains


# ─────────────────────── visitor session expiry ───────────────────────

#: Default idle lifetime of a public widget visitor session, in days.
#: The session token stops working once the visitor has been inactive for
#: this long; activity (restore, chat) slides the window. Override per
#: deployment with WIDGET_SESSION_TTL_DAYS. Invalid values fall back to
#: the default, so a typo can never make sessions permanent.
DEFAULT_WIDGET_SESSION_TTL_DAYS = 30


def widget_session_ttl() -> timedelta:
    """Effective idle lifetime for one visitor session."""
    raw = os.environ.get("WIDGET_SESSION_TTL_DAYS", "")
    try:
        days = int(raw) if str(raw).strip() != "" else DEFAULT_WIDGET_SESSION_TTL_DAYS
    except (TypeError, ValueError):
        days = DEFAULT_WIDGET_SESSION_TTL_DAYS
    return timedelta(days=max(1, min(days, 365)))


def widget_session_expires_at(ws) -> Optional[datetime]:
    """When this visitor session stops being accepted, or None if unknown.

    The window runs from the last activity (set when the session is
    created and refreshed on restore/chat), falling back to the start
    time for rows that predate activity tracking. An explicit
    ``ended_at`` in the past ends the session immediately.
    """
    ended_at = getattr(ws, "ended_at", None)
    if isinstance(ended_at, datetime):
        return _as_utc(ended_at)
    basis = getattr(ws, "last_active_at", None) or getattr(ws, "started_at", None)
    if not isinstance(basis, datetime):
        basis = getattr(ws, "created_at", None)
    if not isinstance(basis, datetime):
        return None
    return _as_utc(basis) + widget_session_ttl()


def widget_session_expired(ws, now: Optional[datetime] = None) -> bool:
    """True when the visitor session must no longer be accepted.

    Fails closed when no expiry can be established from the row: a
    session whose age cannot be proven is not a live session.
    """
    expires_at = widget_session_expires_at(ws)
    if expires_at is None:
        return True
    moment = _as_utc(now) if isinstance(now, datetime) else now_utc()
    return moment >= expires_at


def _as_utc(value: datetime) -> datetime:
    """Treat naive stored timestamps as UTC (the column is timestamptz)."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


# ─────────────────────────── per-widget AI cap ───────────────────────────

#: Default daily AI-message cap for one public widget (denial-of-wallet).
#: Override per deployment with WIDGET_DAILY_AI_MESSAGE_CAP, or per widget
#: with settings["daily_ai_message_cap"]. Exactly -1 disables the
#: per-widget cap (the org-wide daily cap still applies) and 0 blocks AI
#: messages entirely; any other negative or unparsable value is a
#: misconfiguration and falls back to the default, never to unlimited.
DEFAULT_WIDGET_DAILY_AI_MESSAGE_CAP = 100


def widget_daily_ai_cap(widget: Widget) -> int:
    """Effective daily AI-message cap for one widget."""
    raw = (getattr(widget, "settings", None) or {}).get("daily_ai_message_cap")
    if raw is None:
        raw = os.environ.get("WIDGET_DAILY_AI_MESSAGE_CAP", "")
    if isinstance(raw, bool) or str(raw).strip() == "":
        return DEFAULT_WIDGET_DAILY_AI_MESSAGE_CAP
    try:
        cap = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_WIDGET_DAILY_AI_MESSAGE_CAP
    if cap == -1:
        return -1
    if cap < 0:
        return DEFAULT_WIDGET_DAILY_AI_MESSAGE_CAP
    return min(cap, 1_000_000)


def seconds_until_daily_cap_reset(now: Optional[datetime] = None) -> int:
    """Seconds until the daily cap window resets (next UTC midnight).

    The counter bucket is the UTC calendar day, so this is the honest
    ``Retry-After`` for a capped widget: at least one second, never more
    than a day.
    """
    moment = now or now_utc()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    tomorrow = (moment + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return max(1, int((tomorrow - moment).total_seconds()))


async def reserve_widget_daily_message(session: AsyncSession, widget: Widget) -> bool:
    """Atomically count one public-widget AI message against its daily cap.

    Returns False when the widget has used today's allowance; the caller
    must refuse before any model call. This is the denial-of-wallet bound
    for a single embedded widget, on top of the org-wide caps and the
    per-visitor/per-IP rate limits.
    """
    from app.services import usage_service

    return await usage_service.reserve_counter(
        session,
        widget.organization_id,
        f"widget_ai:{widget.id}",
        1,
        limit=widget_daily_ai_cap(widget),
        granularity="day",
    )
