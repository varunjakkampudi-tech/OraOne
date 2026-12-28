"""Security events, infrastructure status and release records."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.operations import (
    DeploymentRecord,
    SecurityEvent,
    SecuritySeverity,
)
from app.database.models.organization import Organization
from app.services.platform_admin.common import _host_metrics, log


# --------------------------------------------------------------------------- #
# Security                                                                     #
# --------------------------------------------------------------------------- #
async def security(session: AsyncSession, limit: int = 50) -> dict[str, Any]:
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
    recent = (
        await session.execute(
            select(
                SecurityEvent.id,
                SecurityEvent.severity,
                SecurityEvent.event_type,
                SecurityEvent.title,
                SecurityEvent.ip_address,
                SecurityEvent.created_at,
                Organization.name,
            )
            .outerjoin(Organization, Organization.id == SecurityEvent.organization_id)
            .order_by(SecurityEvent.created_at.desc())
            .limit(min(limit, 200))
        )
    ).all()
    sev_counts = {s[0]: int(s[1]) for s in by_sev}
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
        "recent": [
            {
                "id": str(r[0]),
                "severity": r[1],
                "event_type": r[2],
                "title": r[3],
                "ip_address": r[4],
                "created_at": r[5].isoformat() if r[5] else None,
                "organization_name": r[6],
            }
            for r in recent
        ],
    }


# --------------------------------------------------------------------------- #
# Infrastructure                                                               #
# --------------------------------------------------------------------------- #
async def infrastructure(session: AsyncSession) -> dict[str, Any]:
    """Service states from real probes and configuration presence only.

    Database is probed live; Redis is pinged when configured; provider
    rows report whether credentials are configured (never their values);
    anything this process cannot probe is ``unknown`` — it is not
    reported operational on faith.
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

    def svc(name, category, status_, latency=None):
        return {
            "name": name,
            "category": category,
            "status": status_,
            "latency_ms": latency,
        }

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
        svc("Telephony (Twilio)", "telephony", configured("TWILIO_ACCOUNT_SID")),
        svc("Frontend / CDN", "edge", "unknown"),
        svc("Background workers", "compute", "unknown"),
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
        },
        "host": _host_metrics(),
        "note": "Operational/down come from live probes in this process; "
        "configured means credentials are present (values never shown); "
        "unknown means this process cannot probe it. Backup detail is on "
        "the Backups page.",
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
