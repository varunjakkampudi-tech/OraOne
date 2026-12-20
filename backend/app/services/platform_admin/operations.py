"""Security events, infrastructure status and release records."""

from __future__ import annotations

from typing import Any, Optional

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
    # Real DB reachability check.
    db_ok = True
    try:
        await session.execute(select(1))
    except Exception:
        db_ok = False

    def svc(
        name: str,
        category: str,
        status_: str = "operational",
        latency: Optional[int] = None,
    ) -> dict[str, Any]:
        return {
            "name": name,
            "category": category,
            "status": status_,
            "latency_ms": latency,
        }

    services = [
        svc("Frontend (CDN)", "edge"),
        svc("Backend API", "compute"),
        svc("API Gateway", "edge"),
        svc("Auth (self-hosted)", "auth"),
        svc("PostgreSQL", "database", "operational" if db_ok else "down"),
        svc("Redis", "cache"),
        svc("Local file storage", "storage"),
        svc("OpenRouter (LLM)", "ai"),
        svc("Twilio", "telephony"),
        svc("Email (SMTP)", "messaging"),
        svc("WebSocket Gateway", "realtime"),
        svc("Background Workers", "compute"),
        svc("Cron Scheduler", "compute"),
    ]
    healthy = sum(1 for s in services if s["status"] == "operational")
    return {
        "services": services,
        "summary": {
            "total": len(services),
            "operational": healthy,
            "down": len(services) - healthy,
        },
        "host": _host_metrics(),
        "note": "Service states are representative; wire live probes per provider for production telemetry.",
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
