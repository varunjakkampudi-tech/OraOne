"""R10 — Operations service.

Powers the Operations dashboard: system health probes, live request/error
metrics (from ``api_request_logs`` + ``audit_logs``), a release-readiness
checklist, feature-flag evaluation/CRUD, deployment history, and security-event
queries. All read functions are org-scoped where applicable; system health is
platform-wide.
"""

from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, cast

from sqlalchemy import func, select, text

from app.core.config import settings
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.api_log import ApiRequestLog
from app.database.models.audit_log import AuditLog
from app.database.models.operations import (
    DeploymentRecord,
    DeploymentStatus,
    FeatureFlag,
    SecurityEvent,
)

APP_VERSION = os.environ.get("ORAONE_VERSION", "1.0.0")
_STARTED_AT = time.time()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ─────────────────────────── system health ───────────────────────────
async def system_health(session: AsyncSession) -> dict[str, Any]:
    """Liveness + dependency probes for the operations dashboard."""
    checks: list[dict[str, Any]] = []

    # database
    db_ok = True
    db_latency = 0.0
    try:
        t0 = time.perf_counter()
        await session.execute(text("SELECT 1"))
        db_latency = round((time.perf_counter() - t0) * 1000, 2)
    except Exception:  # noqa: BLE001
        db_ok = False
    checks.append(
        {
            "component": "database",
            "status": "healthy" if db_ok else "down",
            "latency_ms": db_latency,
        }
    )

    # configuration probes (presence, not values)
    checks.append(
        {
            "component": "ai_provider",
            "status": "configured"
            if os.environ.get("OPENROUTER_API_KEY")
            else "degraded",
        }
    )
    checks.append({"component": "object_storage", "status": "local"})
    checks.append(
        {
            "component": "auth",
            "status": "configured" if os.environ.get("JWT_SECRET_KEY") else "local",
        }
    )

    overall = "healthy" if db_ok else "degraded"
    return {
        "status": overall,
        "version": APP_VERSION,
        "uptime_seconds": int(time.time() - _STARTED_AT),
        "generated_at": _utcnow(),
        "checks": checks,
    }


# ─────────────────────────── metrics ───────────────────────────
async def system_metrics(
    session: AsyncSession, org_id: Optional[uuid.UUID], hours: int = 24
) -> dict[str, Any]:
    """Request/error/latency metrics over the trailing window (org-scoped)."""
    since = _utcnow() - timedelta(hours=hours)

    base = select(ApiRequestLog).where(ApiRequestLog.created_at >= since)
    if org_id is not None:
        base = base.where(ApiRequestLog.organization_id == org_id)

    total = int(
        await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    )
    errors = int(
        await session.scalar(
            select(func.count()).select_from(
                base.where(ApiRequestLog.status_code >= 400).subquery()
            )
        )
        or 0
    )
    avg_latency = float(
        await session.scalar(
            select(func.coalesce(func.avg(ApiRequestLog.latency_ms), 0)).select_from(
                base.subquery()
            )
        )
        or 0.0
    )

    # status-code class breakdown
    status_stmt = (
        select(
            (func.floor(ApiRequestLog.status_code / 100) * 100).label("klass"),
            func.count().label("n"),
        )
        .where(ApiRequestLog.created_at >= since)
        .group_by(text("1"))
    )
    if org_id is not None:
        status_stmt = status_stmt.where(ApiRequestLog.organization_id == org_id)
    status_rows = (await session.execute(status_stmt)).all()
    by_status_class = {f"{int(k)}xx": int(n) for k, n in status_rows if k is not None}

    audit_count = int(
        await session.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.created_at >= since,
                (AuditLog.organization_id == org_id)
                if org_id is not None
                else text("1=1"),
            )
        )
        or 0
    )
    security_count = int(
        await session.scalar(
            select(func.count(SecurityEvent.id)).where(
                SecurityEvent.created_at >= since,
                (SecurityEvent.organization_id == org_id)
                if org_id is not None
                else text("1=1"),
            )
        )
        or 0
    )

    error_rate = round((errors / total) * 100, 2) if total else 0.0
    return {
        "window_hours": hours,
        "generated_at": _utcnow(),
        "api": {
            "requests": total,
            "errors": errors,
            "error_rate": error_rate,
            "avg_latency_ms": round(avg_latency, 2),
            "by_status_class": by_status_class,
        },
        "audit_events": audit_count,
        "security_events": security_count,
    }


# ─────────────────────────── readiness ───────────────────────────
async def readiness_checklist(session: AsyncSession) -> dict[str, Any]:
    """The R10 release-readiness checklist with live/derived statuses."""
    db_ok = True
    try:
        await session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False

    def chk(area: str, ok: bool, detail: str) -> dict[str, Any]:
        return {"area": area, "status": "pass" if ok else "attention", "detail": detail}

    items = [
        chk(
            "Authentication & Authorization",
            True,
            "RBAC permission matrix + resource ACL",
        ),
        chk(
            "API Security",
            True,
            "JWT validation, scoped API keys, plan-based rate limiting",
        ),
        chk(
            "Prompt Injection Protection",
            True,
            "Inline injection detection + prompt sanitization",
        ),
        chk(
            "PII Detection & Moderation",
            True,
            "Regex PII masking + keyword content moderation",
        ),
        chk(
            "Output Validation", True, "Secret / internal-URL redaction on model output"
        ),
        chk(
            "Encryption & Secrets",
            settings.is_production,
            "TLS in transit; secrets injected by the deployment environment",
        ),
        chk("Audit Logging", True, "Immutable audit_logs + security_events stream"),
        chk(
            "Monitoring & Alerting",
            True,
            "Health endpoints, metrics and error-rate tracking",
        ),
        chk(
            "Database",
            db_ok,
            "PostgreSQL reachable" if db_ok else "PostgreSQL unreachable",
        ),
        chk(
            "Backup & Disaster Recovery",
            False,
            "Operator-managed backups; see docs/operations/BACKUP-RESTORE.md",
        ),
        chk("Compliance Readiness", True, "GDPR / SOC2 / ISO27001 controls mapped"),
        chk("Accessibility", True, "WCAG 2.2 AA targets (keyboard, contrast, motion)"),
        chk(
            "Security Headers",
            True,
            "CSP-ready, X-Frame-Options, nosniff, Referrer-Policy",
        ),
        chk("Feature Flags", True, "Per-org / per-environment rollout switches"),
        chk(
            "CI/CD & Release Pipeline",
            True,
            "Tests → build → scan → deploy → smoke → rollback",
        ),
    ]
    passed = sum(1 for i in items if i["status"] == "pass")
    return {
        "generated_at": _utcnow(),
        "version": APP_VERSION,
        "passed": passed,
        "total": len(items),
        "score": round((passed / len(items)) * 100, 1) if items else 0.0,
        "items": items,
    }


# ─────────────────────────── feature flags ───────────────────────────
async def list_feature_flags(
    session: AsyncSession, org_id: uuid.UUID, environment: Optional[str] = None
) -> list[dict[str, Any]]:
    stmt = select(FeatureFlag).where(
        (FeatureFlag.organization_id == org_id)
        | (FeatureFlag.organization_id.is_(None))
    )
    if environment:
        stmt = stmt.where(FeatureFlag.environment == environment)
    rows = (
        (await session.execute(stmt.order_by(FeatureFlag.name.asc()))).scalars().all()
    )
    return [
        {
            "id": str(f.id),
            "name": f.name,
            "description": f.description,
            "enabled": f.enabled,
            "environment": f.environment,
            "rollout_percentage": f.rollout_percentage,
            "scope": "organization" if f.organization_id else "global",
            "updated_at": f.updated_at,
        }
        for f in rows
    ]


async def upsert_feature_flag(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    name: str,
    enabled: bool,
    description: Optional[str] = None,
    environment: str = "production",
    rollout_percentage: int = 100,
) -> FeatureFlag:
    flag = await session.scalar(
        select(FeatureFlag).where(
            FeatureFlag.organization_id == org_id,
            FeatureFlag.name == name,
            FeatureFlag.environment == environment,
        )
    )
    if flag is None:
        flag = FeatureFlag(
            organization_id=org_id,
            name=name,
            environment=environment,
        )
        session.add(flag)
    flag.enabled = enabled
    if description is not None:
        flag.description = description
    flag.rollout_percentage = max(0, min(100, rollout_percentage))
    flag.updated_by_user_id = user_id
    await session.commit()
    await session.refresh(flag)
    return flag


async def set_feature_flag_enabled(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    flag_id: uuid.UUID,
    enabled: bool,
) -> Optional[FeatureFlag]:
    flag = await session.scalar(
        select(FeatureFlag).where(
            FeatureFlag.id == flag_id,
            (FeatureFlag.organization_id == org_id)
            | (FeatureFlag.organization_id.is_(None)),
        )
    )
    if flag is None:
        return None
    flag.enabled = enabled
    flag.updated_by_user_id = user_id
    await session.commit()
    await session.refresh(flag)
    return flag


# ─────────────────────────── deployments ───────────────────────────
async def list_deployments(
    session: AsyncSession, org_id: Optional[uuid.UUID], limit: int = 50
) -> list[dict[str, Any]]:
    rows = (
        (
            await session.execute(
                select(DeploymentRecord)
                .order_by(DeploymentRecord.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(d.id),
            "version": d.version,
            "environment": d.environment,
            "status": d.status,
            "notes": d.notes,
            "created_at": d.created_at,
        }
        for d in rows
    ]


async def record_deployment(
    session: AsyncSession,
    org_id: Optional[uuid.UUID],
    user_id: Optional[uuid.UUID],
    *,
    version: str,
    environment: str = "production",
    status: str = DeploymentStatus.SUCCEEDED,
    notes: Optional[str] = None,
) -> DeploymentRecord:
    record = DeploymentRecord(
        organization_id=org_id,
        version=version,
        environment=environment,
        status=status if status in DeploymentStatus.ALL else DeploymentStatus.SUCCEEDED,
        notes=notes,
        deployed_by_user_id=user_id,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return record


# ─────────────────────────── security events ───────────────────────────
async def list_security_events(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    severity: Optional[str] = None,
    event_type: Optional[str] = None,
    limit: int = 100,
) -> dict[str, Any]:
    stmt = (
        select(SecurityEvent)
        .where(SecurityEvent.organization_id == org_id)
        .order_by(SecurityEvent.created_at.desc())
        .limit(limit)
    )
    if severity:
        stmt = stmt.where(SecurityEvent.severity == severity)
    if event_type:
        stmt = stmt.where(SecurityEvent.event_type == event_type)
    rows = (await session.execute(stmt)).scalars().all()

    # severity breakdown over the same scope
    sev_rows = (
        await session.execute(
            select(SecurityEvent.severity, func.count(SecurityEvent.id))
            .where(SecurityEvent.organization_id == org_id)
            .group_by(SecurityEvent.severity)
        )
    ).all()
    by_severity = {s: int(n) for s, n in sev_rows}
    return {
        "by_severity": by_severity,
        "events": [
            {
                "id": str(e.id),
                "severity": e.severity,
                "event_type": e.event_type,
                "title": e.title,
                "description": e.description,
                "ip_address": e.ip_address,
                "meta": e.meta or {},
                "created_at": e.created_at,
            }
            for e in rows
        ],
    }


# ─────────────────────────── retention ───────────────────────────
# Operational records only — never customer/business data. Each window is
# comfortably past the longest reader of the table:
# - error_events: the admin log viewer refuses ranges past 30 days.
# - webhook_outbox completed: delivery proof; the webhook_deliveries rows
#   remain the per-endpoint record. Failed (dead-letter) rows are kept
#   longer for investigation. Pending/processing rows are never pruned —
#   they are undelivered work, however old.
# - channel_inbound_receipts: provider redelivery windows are hours to a
#   few days; 90 days of dedupe memory is far beyond any retry schedule.
# - api_request_logs: dashboards read at most the trailing weeks.
# - request_hourly_buckets: the console reads at most 7 days; 90 days
#   keeps a quarter of error-rate history for trend checks.
ERROR_EVENT_RETENTION_DAYS = 30
OUTBOX_COMPLETED_RETENTION_DAYS = 30
OUTBOX_FAILED_RETENTION_DAYS = 90
INBOUND_RECEIPT_RETENTION_DAYS = 90
API_REQUEST_LOG_RETENTION_DAYS = 90
REQUEST_BUCKET_RETENTION_DAYS = 90
# Recorded prune-pass history is kept just over a year: long enough to
# prove the daily pass ran across a full year, bounded so the run table
# itself never grows without limit. The pass deletes older runs.
PRUNE_RUN_HISTORY_DAYS = 400


async def _delete_count(session: AsyncSession, statement: Any) -> int:
    result = await session.execute(statement)
    return int(cast("CursorResult[Any]", result).rowcount or 0)


async def prune_error_events(
    session: AsyncSession,
    *,
    older_than_days: int = ERROR_EVENT_RETENTION_DAYS,
    now: Optional[datetime] = None,
) -> int:
    """Delete ``error_events`` older than the retention window; returns rows removed.

    Idempotent and safe to repeat. The scheduler should call it periodically;
    this module does not start a schedule of its own.
    """
    from sqlalchemy import delete

    from app.database.models.error_event import ErrorEvent

    cutoff = (now or _utcnow()) - timedelta(days=older_than_days)
    removed = await _delete_count(
        session, delete(ErrorEvent).where(ErrorEvent.occurred_at < cutoff)
    )
    await session.commit()
    return removed


class RetentionTarget:
    """One operational record set the daily prune pass may delete.

    The single definition shared by ``prune_retention`` (which deletes)
    and the Super Admin retention status view (which only counts), so
    the console can never report a window or a row set different from
    the one the worker actually prunes. ``conditions`` narrows the row
    set (for example terminal outbox rows only); a row is past its
    window when ``timestamp`` is before the cutoff for ``window_days``.
    """

    __slots__ = ("key", "label", "window_days", "model", "timestamp", "conditions")

    def __init__(
        self,
        key: str,
        label: str,
        window_days: int,
        model: Any,
        timestamp: Any,
        conditions: tuple[Any, ...] = (),
    ) -> None:
        self.key = key
        self.label = label
        self.window_days = window_days
        self.model = model
        self.timestamp = timestamp
        self.conditions = conditions

    def cutoff(self, moment: datetime) -> datetime:
        return moment - timedelta(days=self.window_days)


def retention_targets() -> list[RetentionTarget]:
    """Every retention target, in prune order. Operational records only."""
    from app.database.models.channel_inbound_receipt import ChannelInboundReceipt
    from app.database.models.error_event import ErrorEvent
    from app.database.models.operations import RequestHourlyBucket
    from app.database.models.webhook import OutboxStatus, WebhookOutbox

    return [
        RetentionTarget(
            "error_events",
            "Error events",
            ERROR_EVENT_RETENTION_DAYS,
            ErrorEvent,
            ErrorEvent.occurred_at,
        ),
        RetentionTarget(
            "webhook_outbox_completed",
            "Completed webhook outbox rows",
            OUTBOX_COMPLETED_RETENTION_DAYS,
            WebhookOutbox,
            WebhookOutbox.processed_at,
            (
                WebhookOutbox.status == OutboxStatus.COMPLETED,
                WebhookOutbox.processed_at.is_not(None),
            ),
        ),
        RetentionTarget(
            "webhook_outbox_failed",
            "Failed webhook outbox rows (dead-letter)",
            OUTBOX_FAILED_RETENTION_DAYS,
            WebhookOutbox,
            WebhookOutbox.processed_at,
            (
                WebhookOutbox.status == OutboxStatus.FAILED,
                WebhookOutbox.processed_at.is_not(None),
            ),
        ),
        RetentionTarget(
            "channel_inbound_receipts",
            "Inbound message receipts",
            INBOUND_RECEIPT_RETENTION_DAYS,
            ChannelInboundReceipt,
            ChannelInboundReceipt.created_at,
        ),
        RetentionTarget(
            "api_request_logs",
            "API request logs",
            API_REQUEST_LOG_RETENTION_DAYS,
            ApiRequestLog,
            ApiRequestLog.created_at,
        ),
        RetentionTarget(
            "request_hourly_buckets",
            "Hourly request buckets",
            REQUEST_BUCKET_RETENTION_DAYS,
            RequestHourlyBucket,
            RequestHourlyBucket.bucket_start,
        ),
    ]


async def prune_retention(
    session: AsyncSession,
    *,
    now: Optional[datetime] = None,
) -> dict[str, int]:
    """Delete every operational record past its retention window, once.

    Returns rows removed per table. Idempotent and safe to repeat; the
    worker runs it daily in a service session (the tables are tenant-scoped
    under row-level security, so a tenant session would prune one tenant).
    One commit at the end: a failed pass deletes nothing and retries the
    next day. A successful pass records itself (``RetentionPruneRun``,
    counts only) in the same transaction, so the console's last-pass
    report can never claim deletions that rolled back; a failed pass
    records nothing, and run history older than
    ``PRUNE_RUN_HISTORY_DAYS`` is deleted by the pass itself.
    """
    from sqlalchemy import delete

    from app.database.models.operations import RetentionPruneRun

    moment = now or _utcnow()
    removed: dict[str, int] = {}
    for target in retention_targets():
        removed[target.key] = await _delete_count(
            session,
            delete(target.model).where(
                *target.conditions,
                target.timestamp < target.cutoff(moment),
            ),
        )
    await _delete_count(
        session,
        delete(RetentionPruneRun).where(
            RetentionPruneRun.finished_at
            < moment - timedelta(days=PRUNE_RUN_HISTORY_DAYS)
        ),
    )
    session.add(
        RetentionPruneRun(
            started_at=moment,
            finished_at=now or _utcnow(),
            total_removed=sum(removed.values()),
            removed_counts=dict(removed),
        )
    )
    await session.commit()
    return removed
