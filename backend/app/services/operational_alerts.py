"""Operational alerts: recorded conditions the console can show.

One ``operational_alerts`` row per condition, keyed by a stable
``alert_key``. Evaluators upsert while a condition holds, resolve
when it clears, and reopen on recurrence, so a still-true condition
updates one firing row (``occurrence_count`` grows) instead of
piling up duplicates. This module is the shared mechanism: the
error-rate breach evaluator below is the first user, and the
worker-stale / security-unacknowledged conditions reuse
:func:`upsert_alert`, :func:`resolve_alert` and :func:`list_alerts`
with their own keys and kinds.

A recorded alert is not a delivered notification. Operator paging
(``app.services.operator_paging``) runs after an evaluation commits
and records its outcome on the row's ``last_page_*`` columns; a
firing row alone means the condition was measured and recorded,
never that an operator was paged.

Transaction ownership follows the neighbouring services
(``worker_heartbeat.record_heartbeat``): these functions flush but
do not commit — the caller owns the transaction. Callers must run
under the RLS service context (``operational_alerts`` and
``request_hourly_buckets`` are service-only tables); the
platform-admin dependency stamps it for console routes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.operations import (
    OperationalAlert,
    OperationalAlertKind,
    OperationalAlertStatus,
)
from app.services import request_buckets

log = logging.getLogger("app.operational_alerts")

#: Platform error-rate target: server (5xx) errors must stay at or
#: below this share of observed requests (Super Admin checklist
#: section 2). Kept in step with
#: ``app.services.platform_admin.console.ERROR_RATE_TARGET_PCT``.
ERROR_RATE_TARGET_PCT = 0.5

#: Alert identity for the error-rate breach condition.
ERROR_RATE_ALERT_KEY = OperationalAlertKind.ERROR_RATE_BREACH

#: Hourly buckets per breach evaluation: the current (partial) UTC
#: hour plus the previous complete hour. That is the shortest window
#: the hourly buckets support honestly — one bucket alone resets at
#: every hour boundary and can hold only minutes of data, while two
#: buckets always cover at least the last complete hour plus the
#: current partial hour (60-120 minutes of traffic) and still react
#: far faster than the trailing-24-hour console figure, which would
#: dilute a fresh outage for a day. The window is labelled by its
#: bucket starts, never as an exact rolling span.
ERROR_RATE_WINDOW_BUCKETS = 2

#: Minimum requests in the window before the rate may fire or
#: resolve an alert. Below this floor a handful of requests (one 5xx
#: in ten requests reads as 10%) must not page anyone, and a quiet
#: window must not clear a firing alert either.
ERROR_RATE_MIN_REQUESTS = 100


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _get_by_key(db: AsyncSession, alert_key: str) -> Optional[OperationalAlert]:
    return await db.scalar(
        select(OperationalAlert).where(OperationalAlert.alert_key == alert_key)
    )


async def upsert_alert(
    db: AsyncSession,
    *,
    alert_key: str,
    kind: str,
    severity: str,
    summary: str,
    details: Optional[dict[str, Any]],
    now: datetime,
) -> OperationalAlert:
    """Record ``alert_key`` as firing; flush, caller commits.

    First sight inserts a firing row. A still-firing row updates its
    summary/details/severity and ``last_evaluated_at`` and increments
    ``occurrence_count``. A resolved row reopens: status back to
    firing, ``resolved_at`` cleared, ``first_fired_at`` reset to
    ``now`` (the current episode's start) and ``occurrence_count``
    incremented for the new episode.
    """
    row = await _get_by_key(db, alert_key)
    if row is None:
        row = OperationalAlert(
            alert_key=alert_key,
            kind=kind,
            severity=severity,
            status=OperationalAlertStatus.FIRING,
            summary=summary,
            details=details,
            first_fired_at=now,
            last_evaluated_at=now,
            resolved_at=None,
            occurrence_count=1,
        )
        db.add(row)
    else:
        if row.status == OperationalAlertStatus.RESOLVED:
            row.status = OperationalAlertStatus.FIRING
            row.resolved_at = None
            row.first_fired_at = now
        row.kind = kind
        row.severity = severity
        row.summary = summary
        row.details = details
        row.last_evaluated_at = now
        row.occurrence_count = (row.occurrence_count or 0) + 1
    await db.flush()
    return row


async def resolve_alert(db: AsyncSession, *, alert_key: str, now: datetime) -> bool:
    """Resolve a firing alert; flush, caller commits.

    Returns True only when this call moved firing → resolved.
    Absent or already-resolved alerts return False and write nothing,
    so evaluators can call this on every healthy pass.
    """
    row = await _get_by_key(db, alert_key)
    if row is None or row.status != OperationalAlertStatus.FIRING:
        return False
    row.status = OperationalAlertStatus.RESOLVED
    row.resolved_at = now
    row.last_evaluated_at = now
    await db.flush()
    return True


async def list_alerts(
    db: AsyncSession, *, status: Optional[str] = None, limit: int = 50
) -> list[OperationalAlert]:
    """Alerts, most recently evaluated first, optionally by status."""
    stmt = select(OperationalAlert)
    if status is not None:
        stmt = stmt.where(OperationalAlert.status == status)
    stmt = stmt.order_by(OperationalAlert.last_evaluated_at.desc()).limit(limit)
    return list((await db.scalars(stmt)).all())


def alert_dict(row: OperationalAlert) -> dict[str, Any]:
    """Console/API shape for one alert row."""
    return {
        "id": str(row.id) if row.id else None,
        "alert_key": row.alert_key,
        "kind": row.kind,
        "severity": row.severity,
        "status": row.status,
        "summary": row.summary,
        "details": row.details,
        "first_fired_at": row.first_fired_at.isoformat()
        if row.first_fired_at
        else None,
        "last_evaluated_at": row.last_evaluated_at.isoformat()
        if row.last_evaluated_at
        else None,
        "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
        "occurrence_count": row.occurrence_count,
        "last_paged_at": row.last_paged_at.isoformat() if row.last_paged_at else None,
        "last_page_status": row.last_page_status,
        "last_page_event": row.last_page_event,
        "last_paged_severity": row.last_paged_severity,
        "last_page_http_status": row.last_page_http_status,
        "last_page_error": row.last_page_error,
        "page_count": row.page_count,
    }


@dataclass(frozen=True)
class ErrorRateEvaluation:
    """Decision of one breach evaluation, with its measurements.

    ``decision`` is one of ``firing`` (rate above target on
    sufficient volume; alert upserted), ``resolved`` (rate at or
    below target on sufficient volume; alert resolved if it was
    firing), ``insufficient_data`` (window below the volume floor;
    nothing fired or resolved) or ``no_data`` (buckets unreadable;
    nothing fired or resolved — an unreadable store must never clear
    a firing alert).
    """

    decision: str
    window_buckets: int
    window_start: Optional[str]
    total_requests: Optional[int]
    server_errors: Optional[int]
    error_rate_pct: Optional[float]
    target_pct: float
    min_requests: int
    alert: Optional[dict[str, Any]]
    resolved: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "window_buckets": self.window_buckets,
            "window_start": self.window_start,
            "total_requests": self.total_requests,
            "server_errors": self.server_errors,
            "error_rate_pct": self.error_rate_pct,
            "target_pct": self.target_pct,
            "min_requests": self.min_requests,
            "alert": self.alert,
            "resolved": self.resolved,
        }


async def evaluate_error_rate_breach(
    db: AsyncSession,
    *,
    now: Optional[datetime] = None,
    target_pct: float = ERROR_RATE_TARGET_PCT,
    min_requests: int = ERROR_RATE_MIN_REQUESTS,
    window_buckets: int = ERROR_RATE_WINDOW_BUCKETS,
) -> ErrorRateEvaluation:
    """Evaluate the 5xx rate against the target; flush, caller commits.

    Reads the persisted hourly buckets (``request_hourly_buckets``)
    over the trailing ``window_buckets`` buckets — by default the
    current partial hour plus the previous complete hour, the
    shortest honest window (see :data:`ERROR_RATE_WINDOW_BUCKETS`).
    Above target with at least ``min_requests`` requests, the
    ``error_rate_breach`` alert is upserted firing at severity high.
    At or below target with sufficient volume, the alert is
    resolved. Below the volume floor, or when the buckets cannot be
    read at all, nothing fires and nothing resolves: a quiet or
    unreadable window is not evidence of recovery.

    Buckets store request/error counts only — no latency — so this
    evaluator makes no latency claim.
    """
    reference = now or _now()
    totals = await request_buckets.persisted_totals(
        db, now=reference, hours=window_buckets
    )
    if totals is None:
        log.warning("error_rate_breach.no_data")
        return ErrorRateEvaluation(
            decision="no_data",
            window_buckets=window_buckets,
            window_start=None,
            total_requests=None,
            server_errors=None,
            error_rate_pct=None,
            target_pct=target_pct,
            min_requests=min_requests,
            alert=None,
            resolved=False,
        )
    total = int(totals["total_requests"])
    errors = int(totals["server_errors"])
    rate = round((errors / total) * 100, 3) if total > 0 else None
    if total < min_requests:
        return ErrorRateEvaluation(
            decision="insufficient_data",
            window_buckets=window_buckets,
            window_start=totals["window_start"],
            total_requests=total,
            server_errors=errors,
            error_rate_pct=rate,
            target_pct=target_pct,
            min_requests=min_requests,
            alert=None,
            resolved=False,
        )
    assert rate is not None  # total >= min_requests >= 1 here
    details: dict[str, Any] = {
        "window_buckets": window_buckets,
        "window_start": totals["window_start"],
        "latest_bucket_start": totals["latest_bucket_start"],
        "total_requests": total,
        "server_errors": errors,
        "error_rate_pct": rate,
        "target_pct": target_pct,
        "min_requests": min_requests,
    }
    if rate > target_pct:
        row = await upsert_alert(
            db,
            alert_key=ERROR_RATE_ALERT_KEY,
            kind=OperationalAlertKind.ERROR_RATE_BREACH,
            severity="high",
            summary=(
                f"Server error rate {rate}% over the last "
                f"{window_buckets} hourly buckets ({errors} of {total} "
                f"requests) is above the {target_pct}% target."
            ),
            details=details,
            now=reference,
        )
        return ErrorRateEvaluation(
            decision="firing",
            window_buckets=window_buckets,
            window_start=totals["window_start"],
            total_requests=total,
            server_errors=errors,
            error_rate_pct=rate,
            target_pct=target_pct,
            min_requests=min_requests,
            alert=alert_dict(row),
            resolved=False,
        )
    resolved = await resolve_alert(db, alert_key=ERROR_RATE_ALERT_KEY, now=reference)
    return ErrorRateEvaluation(
        decision="resolved",
        window_buckets=window_buckets,
        window_start=totals["window_start"],
        total_requests=total,
        server_errors=errors,
        error_rate_pct=rate,
        target_pct=target_pct,
        min_requests=min_requests,
        alert=None,
        resolved=resolved,
    )
