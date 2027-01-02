"""Security events, infrastructure status and release records."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.operations import (
    DeploymentRecord,
    SecurityEvent,
    SecurityEventStatus,
    SecuritySeverity,
)
from app.database.models.organization import Organization
from app.services.channels.config import twilio_env_configured
from app.services.platform_admin.common import _host_metrics, log
from app.services.worker_heartbeat import worker_status_summary


# --------------------------------------------------------------------------- #
# Security                                                                     #
# --------------------------------------------------------------------------- #
class SecurityEventNotFound(LookupError):
    """No security event with that id (HTTP 404 at the route)."""


class SecurityEventUnavailable(Exception):
    """The security-event store could not be read for a detail request."""


class SecurityEventTransitionError(ValueError):
    """The requested triage move is not allowed from the current state.

    Carries the current status so the route can answer 409 with the
    honest state instead of pretending the move happened.
    """

    def __init__(self, current_status: str, action: str) -> None:
        self.current_status = current_status
        self.action = action
        super().__init__(f"Cannot {action} a security event that is {current_status}.")


def security_event_dict(event: SecurityEvent) -> dict[str, Any]:
    """Console view of one event, including its triage state."""
    return {
        "id": str(event.id),
        "severity": event.severity,
        "event_type": event.event_type,
        "title": event.title,
        "ip_address": event.ip_address,
        "created_at": event.created_at.isoformat() if event.created_at else None,
        "status": event.status,
        "acknowledged_at": (
            event.acknowledged_at.isoformat() if event.acknowledged_at else None
        ),
        "acknowledged_by_user_id": (
            str(event.acknowledged_by_user_id)
            if event.acknowledged_by_user_id
            else None
        ),
        "resolved_at": event.resolved_at.isoformat() if event.resolved_at else None,
        "resolved_by_user_id": (
            str(event.resolved_by_user_id) if event.resolved_by_user_id else None
        ),
        "resolution_note": event.resolution_note,
    }


async def security(
    session: AsyncSession,
    limit: int = 50,
    status_filter: Optional[str] = None,
) -> dict[str, Any]:
    """Security events by severity/type/triage status, plus the recent list.

    ``status_filter`` (open / acknowledged / resolved) narrows only the
    recent list; the counts always describe every recorded event, and
    ``by_status`` reports all three states (zero included) so the
    console filter never hides an empty state.
    """
    by_sev = (
        await session.execute(
            select(SecurityEvent.severity, func.count(SecurityEvent.id)).group_by(
                SecurityEvent.severity
            )
        )
    ).all()
    by_type = (
        await session.execute(
            select(SecurityEvent.event_type, func.count(SecurityEvent.id))
            .group_by(SecurityEvent.event_type)
            .order_by(func.count(SecurityEvent.id).desc())
            .limit(12)
        )
    ).all()
    by_status_rows = (
        await session.execute(
            select(SecurityEvent.status, func.count(SecurityEvent.id)).group_by(
                SecurityEvent.status
            )
        )
    ).all()
    recent_query = (
        select(
            SecurityEvent.id,
            SecurityEvent.severity,
            SecurityEvent.event_type,
            SecurityEvent.title,
            SecurityEvent.ip_address,
            SecurityEvent.created_at,
            Organization.name,
            SecurityEvent.status,
            SecurityEvent.acknowledged_at,
            SecurityEvent.resolved_at,
            SecurityEvent.resolution_note,
        )
        .outerjoin(Organization, Organization.id == SecurityEvent.organization_id)
        .order_by(SecurityEvent.created_at.desc())
        .limit(min(limit, 200))
    )
    if status_filter is not None:
        recent_query = recent_query.where(SecurityEvent.status == status_filter)
    recent = (await session.execute(recent_query)).all()
    sev_counts = {s[0]: int(s[1]) for s in by_sev}
    status_counts = {row[0]: int(row[1]) for row in by_status_rows}
    critical = sev_counts.get(SecuritySeverity.CRITICAL, 0) + sev_counts.get(
        SecuritySeverity.HIGH, 0
    )
    total = sum(sev_counts.values())
    score = (
        100 if total == 0 else max(0, 100 - min(100, critical * 8 + (total - critical)))
    )
    return {
        "security_score": score,
        "by_severity": [{"severity": s[0], "count": int(s[1])} for s in by_sev],
        "by_type": [{"type": t[0], "count": int(t[1])} for t in by_type],
        "by_status": [
            {"status": status, "count": status_counts.get(status, 0)}
            for status in SecurityEventStatus.ALL
        ],
        "status_filter": status_filter,
        "recent": [
            {
                "id": str(r[0]),
                "severity": r[1],
                "event_type": r[2],
                "title": r[3],
                "ip_address": r[4],
                "created_at": r[5].isoformat() if r[5] else None,
                "organization_name": r[6],
                "status": r[7],
                "acknowledged_at": r[8].isoformat() if r[8] else None,
                "resolved_at": r[9].isoformat() if r[9] else None,
                "resolution_note": r[10],
            }
            for r in recent
        ],
    }


def _iso_utc(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    # Event times are written in UTC; a naive value from a driver that
    # drops the offset is still UTC, never local time.
    aware = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return aware.isoformat()


_SECURITY_EVENT_DETAIL_NOTE = (
    "One recorded security event, read-only. The event's recorded "
    "description and metadata are free-form detection detail and can "
    "carry payload content, so they are not shown in the admin "
    "console. Assigning an event to an operator is not offered."
)


async def get_security_event_detail(
    session: AsyncSession,
    event_id: uuid.UUID,
    *,
    now: Optional[datetime] = None,
) -> Optional[dict[str, Any]]:
    """One recorded security event in detail, or ``None`` if absent.

    Only the allow-listed safe fields leave the server: identity,
    severity, type, title, source (IP address, user agent), the
    organization and recorded user ids, triage state with its
    acknowledgement/resolution actors and note, and timestamps. The
    free-form ``description`` and the ``meta`` JSON are never
    returned — they are detection detail that can carry payload
    content or secrets. Raises :class:`SecurityEventUnavailable`
    when the store cannot be read, so the route can answer honestly
    instead of a false 404.
    """
    try:
        row = (
            await session.execute(
                select(SecurityEvent, Organization.name)
                .outerjoin(
                    Organization,
                    Organization.id == SecurityEvent.organization_id,
                )
                .where(SecurityEvent.id == event_id)
            )
        ).first()
    except Exception as e:
        log.warning("security event detail failed: %s", type(e).__name__)
        raise SecurityEventUnavailable from e
    if row is None:
        return None
    event, organization_name = row[0], row[1]
    generated_at = now or datetime.now(timezone.utc)
    if generated_at.tzinfo is None:
        generated_at = generated_at.replace(tzinfo=timezone.utc)
    return {
        "generated_at": generated_at.isoformat(),
        "event": {
            **security_event_dict(event),
            "created_at": _iso_utc(event.created_at),
            "acknowledged_at": _iso_utc(event.acknowledged_at),
            "resolved_at": _iso_utc(event.resolved_at),
            "organization_id": (
                str(event.organization_id) if event.organization_id else None
            ),
            "organization_name": organization_name,
            "user_id": str(event.user_id) if event.user_id else None,
            "user_agent": event.user_agent,
            "updated_at": _iso_utc(event.updated_at),
        },
        "note": _SECURITY_EVENT_DETAIL_NOTE,
    }


async def _triage_security_event(
    session: AsyncSession,
    event_id: uuid.UUID,
    *,
    action: str,
    actor_user_id: uuid.UUID,
    note: Optional[str] = None,
    now: Optional[datetime] = None,
) -> tuple[SecurityEvent, bool, str]:
    """Move one event along open → acknowledged → resolved.

    Returns ``(event, changed, previous_status)``. Repeating the move
    that produced the current state is idempotent: the original actor
    and timestamp stand and ``changed`` is False, so a retried request
    never rewrites history. Skipping a state (resolving an open event)
    or acting on a resolved event raises
    :class:`SecurityEventTransitionError`. The row is locked for the
    update so two administrators cannot race a transition.
    """
    event = await session.scalar(
        select(SecurityEvent).where(SecurityEvent.id == event_id).with_for_update()
    )
    if event is None:
        raise SecurityEventNotFound(str(event_id))
    previous = event.status
    target = (
        SecurityEventStatus.ACKNOWLEDGED
        if action == "acknowledge"
        else SecurityEventStatus.RESOLVED
    )
    if previous == target:
        return event, False, previous
    allowed_from = (
        SecurityEventStatus.OPEN
        if action == "acknowledge"
        else SecurityEventStatus.ACKNOWLEDGED
    )
    if previous != allowed_from:
        raise SecurityEventTransitionError(previous, action)
    moment = now or datetime.now(timezone.utc)
    event.status = target
    if action == "acknowledge":
        event.acknowledged_at = moment
        event.acknowledged_by_user_id = actor_user_id
    else:
        event.resolved_at = moment
        event.resolved_by_user_id = actor_user_id
        cleaned = (note or "").strip()
        event.resolution_note = cleaned or None
    await session.commit()
    await session.refresh(event)
    return event, True, previous


async def acknowledge_security_event(
    session: AsyncSession,
    event_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    now: Optional[datetime] = None,
) -> tuple[SecurityEvent, bool, str]:
    """Mark an open event acknowledged (idempotent when already so)."""
    return await _triage_security_event(
        session,
        event_id,
        action="acknowledge",
        actor_user_id=actor_user_id,
        now=now,
    )


async def resolve_security_event(
    session: AsyncSession,
    event_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    note: Optional[str] = None,
    now: Optional[datetime] = None,
) -> tuple[SecurityEvent, bool, str]:
    """Resolve an acknowledged event (idempotent when already resolved)."""
    return await _triage_security_event(
        session,
        event_id,
        action="resolve",
        actor_user_id=actor_user_id,
        note=note,
        now=now,
    )


# --------------------------------------------------------------------------- #
# Infrastructure                                                               #
# --------------------------------------------------------------------------- #
async def infrastructure(session: AsyncSession) -> dict[str, Any]:
    """Service states from real probes and configuration presence only.

    Database is probed live; Redis is pinged when configured; the
    background worker reports from its recorded heartbeats (alive only
    while a heartbeat is recent, ``stale`` when writes have stopped,
    ``unknown`` before the first heartbeat); provider rows report
    whether credentials are configured (never their values); anything
    this process cannot probe is ``unknown`` — it is not reported
    operational on faith.
    """
    import os
    import time

    db_ok, db_latency = True, None
    try:
        started = time.perf_counter()
        await session.execute(select(1))
        db_latency = round((time.perf_counter() - started) * 1000, 2)
    except Exception:
        db_ok = False

    redis_url = os.environ.get("REDIS_URL", "").strip()
    if not redis_url:
        redis_status = "not_configured"
    else:
        try:
            import redis as _redis

            _redis.Redis.from_url(
                redis_url, socket_connect_timeout=2, socket_timeout=2
            ).ping()
            redis_status = "operational"
        except Exception:
            redis_status = "down"

    def configured(*keys: str) -> str:
        return (
            "configured"
            if any(os.environ.get(k, "").strip() for k in keys)
            else "not_configured"
        )

    def svc(name, category, status_, latency=None, detail=None):
        return {
            "name": name,
            "category": category,
            "status": status_,
            "latency_ms": latency,
            "detail": detail,
        }

    worker = await worker_status_summary(session)
    if worker["status"] == "alive":
        worker_status = "operational"
        worker_detail = (
            f"Heartbeat {worker['last_seen_age_seconds']} seconds ago "
            f"({worker['alive_count']} alive, {worker['stale_count']} stale)"
        )
    elif worker["status"] == "stale":
        worker_status = "stale"
        worker_detail = (
            f"Last heartbeat {worker['last_seen_age_seconds']} seconds ago; "
            "scheduled workflows and webhook delivery are not running"
        )
    else:
        worker_status = "unknown"
        worker_detail = "No worker heartbeat recorded yet"

    services = [
        svc("Backend API (this process)", "compute", "operational"),
        svc("PostgreSQL", "database", "operational" if db_ok else "down", db_latency),
        svc("Redis", "cache", redis_status),
        svc("AI provider (OpenRouter)", "ai", configured("OPENROUTER_API_KEY")),
        svc(
            "Email provider",
            "messaging",
            configured("RESEND_API_KEY", "SMTP_HOST", "SMTP_PASSWORD"),
        ),
        svc(
            "Telephony (Twilio)",
            "telephony",
            "configured" if twilio_env_configured(os.environ) else "not_configured",
        ),
        svc("Frontend / CDN", "edge", "unknown"),
        svc("Background workers", "compute", worker_status, detail=worker_detail),
        svc("Backup storage", "storage", "unknown"),
    ]
    probed = [s for s in services if s["status"] in ("operational", "down")]
    healthy = sum(1 for s in probed if s["status"] == "operational")
    return {
        "services": services,
        "summary": {
            "total": len(services),
            "operational": healthy,
            "down": len(probed) - healthy,
            "probed": len(probed),
            "unknown": sum(1 for s in services if s["status"] == "unknown"),
            "not_configured": sum(
                1 for s in services if s["status"] == "not_configured"
            ),
            "stale": sum(1 for s in services if s["status"] == "stale"),
        },
        "host": _host_metrics(),
        "note": "Operational/down come from live probes in this process "
        "or a recent worker heartbeat; stale means the worker heartbeat "
        "has stopped; configured means credentials are present (values "
        "never shown); unknown means this process cannot probe it. "
        "Backup detail is on the Backups page.",
        "worker": worker,
    }


# --------------------------------------------------------------------------- #
# Releases / deployments                                                       #
# --------------------------------------------------------------------------- #
async def releases(session: AsyncSession, limit: int = 30) -> list[dict[str, Any]]:
    try:
        rows = (
            await session.scalars(
                select(DeploymentRecord)
                .order_by(DeploymentRecord.created_at.desc())
                .limit(min(limit, 100))
            )
        ).all()
    except Exception as e:
        log.warning("releases query failed: %s", e)
        return []
    return [
        {
            "id": str(r.id),
            "version": r.version,
            "environment": r.environment,
            "status": r.status,
            "notes": r.notes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
