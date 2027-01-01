"""Stale-signal alert evaluators on the shared alert record.

Three conditions that mean "a signal stopped, or nobody is looking":

- ``worker_stale`` — heartbeat rows exist but none is recent, using
  the exact staleness semantics of
  :mod:`app.services.worker_heartbeat` (``STALE_AFTER_SECONDS``,
  three missed 30-second writes; ``summarise_heartbeats`` decides
  alive/stale/never-seen, this module never re-derives it).
- ``security_unacknowledged`` — high/critical security events still
  ``open`` (never acknowledged) older than
  :data:`SECURITY_UNACKNOWLEDGED_AFTER_HOURS`.
- ``backup_stale`` — recorded backup runs exist but the latest
  attempt failed, or the last successful backup is older than the
  shared staleness threshold
  (``app.services.platform_admin.backup_records`` decides; this
  module never re-derives it).

Both reuse :func:`app.services.operational_alerts.upsert_alert` and
:func:`app.services.operational_alerts.resolve_alert`; no new table
or migration. As there, a recorded alert is not a delivered
notification: operator paging (``app.services.operator_paging``)
runs after an evaluation commits and records its outcome on the
row, and periodic evaluation runs in the background worker and API
processes (``app.services.alert_evaluation``), so a firing row
alone still never means an operator was paged.

Fail-closed on missing data, matching the error-rate evaluator:
never-seen heartbeats, never-recorded backups and unreadable stores
fire nothing and resolve nothing. A backup that has never been
recorded is a setup state (recording not switched on yet), not
evidence a backup is stale. In particular a worker that has never reported is
a setup state (not deployed yet), not a stale signal, and if rows
that once fired later disappear (pruned after a week, or the table
becomes unreadable) that absence is not evidence of recovery, so a
firing alert is left untouched until a recent heartbeat proves the
worker is back.

Transaction ownership follows the neighbouring services: these
functions flush but do not commit — the caller owns the transaction.
Callers must run under the RLS service context (``operational_alerts``
and ``worker_heartbeats`` are service-only tables); the
platform-admin dependency stamps it for console routes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.operations import (
    OperationalAlertKind,
    SecurityEvent,
    SecurityEventStatus,
    SecuritySeverity,
    WorkerHeartbeat,
)
from app.services.operational_alerts import alert_dict, resolve_alert, upsert_alert
from app.services.worker_heartbeat import (
    MAX_WORKERS_LISTED,
    STALE_AFTER_SECONDS,
    summarise_heartbeats,
)

log = logging.getLogger("app.stale_signal_alerts")

#: Alert identity for the stale-worker condition. One platform-level
#: alert, not one per worker row: this deployment runs a single
#: background worker, and heartbeat rows are per process identity
#: (name + hostname + pid), so old rows are dead incarnations from
#: restarts. A per-row alert would fire for every superseded pid
#: even while its replacement is alive; the condition that matters
#: is "no worker is alive", which is one platform condition.
WORKER_STALE_ALERT_KEY = OperationalAlertKind.WORKER_STALE

#: Alert identity for the unacknowledged-security-events condition.
SECURITY_UNACKNOWLEDGED_ALERT_KEY = OperationalAlertKind.SECURITY_UNACKNOWLEDGED

#: Alert identity for the stale/failed recorded-backup condition.
BACKUP_STALE_ALERT_KEY = OperationalAlertKind.BACKUP_STALE

#: How long a high/critical security event may sit ``open`` before
#: the alert fires. Acknowledging is a one-step triage action ("a
#: human has seen this"), not a resolution, so a full day
#: unacknowledged means nobody has looked at all. Shorter would
#: fire routinely outside working hours for a small operator team;
#: longer would leave a critical event unseen across multiple days.
SECURITY_UNACKNOWLEDGED_AFTER_HOURS = 24

#: Severities that age into the alert. Low/medium/info events are
#: routine signal volume; only high and critical demand triage.
SECURITY_AGED_SEVERITIES = (SecuritySeverity.HIGH, SecuritySeverity.CRITICAL)

#: Event ids recorded in alert details (oldest first). Counts stay
#: exact; only the id list is capped so details cannot grow without
#: bound. No title, description, actor or payload is ever recorded.
SECURITY_EVENT_IDS_CAP = 20


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class WorkerStaleEvaluation:
    """Decision of one worker-staleness evaluation.

    ``decision`` is ``firing`` (rows exist, none recent; alert
    upserted), ``resolved`` (a recent heartbeat exists; alert
    resolved if it was firing), ``never_seen`` (no heartbeat has
    ever been recorded; nothing fired or resolved) or ``no_data``
    (heartbeats unreadable; nothing fired or resolved — an
    unreadable store must never clear a firing alert).
    ``worker_status`` carries the heartbeat summary's own state
    (``alive`` / ``stale`` / ``never_seen``), or ``unknown`` when
    the read failed.
    """

    decision: str
    worker_status: str
    stale_after_seconds: int
    last_seen_at: Optional[str]
    last_seen_age_seconds: Optional[float]
    alive_count: int
    stale_count: int
    alert: Optional[dict[str, Any]]
    resolved: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "worker_status": self.worker_status,
            "stale_after_seconds": self.stale_after_seconds,
            "last_seen_at": self.last_seen_at,
            "last_seen_age_seconds": self.last_seen_age_seconds,
            "alive_count": self.alive_count,
            "stale_count": self.stale_count,
            "alert": self.alert,
            "resolved": self.resolved,
        }


@dataclass(frozen=True)
class SecurityUnacknowledgedEvaluation:
    """Decision of one unacknowledged-security-events evaluation.

    ``decision`` is ``firing`` (aged open high/critical events
    exist; alert upserted, severity critical when any aged event is
    critical), ``resolved`` (none aged; alert resolved if it was
    firing) or ``no_data`` (events unreadable; nothing fired or
    resolved). Counts are exact; ``event_ids`` in the alert details
    is capped at :data:`SECURITY_EVENT_IDS_CAP`.
    """

    decision: str
    threshold_hours: int
    aged_count: Optional[int]
    counts_by_severity: dict[str, int]
    oldest_age_hours: Optional[float]
    alert: Optional[dict[str, Any]]
    resolved: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "threshold_hours": self.threshold_hours,
            "aged_count": self.aged_count,
            "counts_by_severity": self.counts_by_severity,
            "oldest_age_hours": self.oldest_age_hours,
            "alert": self.alert,
            "resolved": self.resolved,
        }


@dataclass(frozen=True)
class BackupStaleEvaluation:
    """Decision of one recorded-backup staleness evaluation.

    ``decision`` is ``firing`` (recorded runs exist and the latest
    attempt failed or the last success is past the staleness
    threshold; alert upserted), ``resolved`` (latest recorded backup
    succeeded within the threshold; alert resolved if it was
    firing), ``never_recorded`` (no backup run has ever been
    recorded; nothing fired or resolved) or ``no_data`` (backup
    records unreadable; nothing fired or resolved).
    ``record_status`` carries the backup summary's own state
    (``ok`` / ``stale`` / ``failed`` / ``never_recorded`` /
    ``unknown``).
    """

    decision: str
    record_status: str
    stale_after_hours: float
    last_success_age_hours: Optional[float]
    backup_stale: Optional[bool]
    alert: Optional[dict[str, Any]]
    resolved: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "record_status": self.record_status,
            "stale_after_hours": self.stale_after_hours,
            "last_success_age_hours": self.last_success_age_hours,
            "backup_stale": self.backup_stale,
            "alert": self.alert,
            "resolved": self.resolved,
        }


@dataclass(frozen=True)
class StaleSignalsEvaluation:
    """All stale-signal decisions from one evaluation pass."""

    worker_stale: WorkerStaleEvaluation
    security_unacknowledged: SecurityUnacknowledgedEvaluation
    backup_stale: BackupStaleEvaluation

    def to_dict(self) -> dict[str, Any]:
        return {
            "worker_stale": self.worker_stale.to_dict(),
            "security_unacknowledged": self.security_unacknowledged.to_dict(),
            "backup_stale": self.backup_stale.to_dict(),
        }


async def evaluate_worker_stale(
    db: AsyncSession, *, now: Optional[datetime] = None
) -> WorkerStaleEvaluation:
    """Evaluate worker heartbeat staleness; flush, caller commits.

    Reads the most recent heartbeat rows and lets
    :func:`summarise_heartbeats` classify them with the shared
    ``STALE_AFTER_SECONDS`` threshold. Stale upserts the single
    ``worker_stale`` alert at severity high with the last-seen age
    and a per-row summary (worker name, hostname, pid, version,
    age, state — no credentials exist in these rows). Alive
    resolves it. Never-seen and unreadable leave any existing
    alert exactly as it is (see module docstring).
    """
    reference = now or _now()
    try:
        rows = (
            await db.scalars(
                select(WorkerHeartbeat)
                .order_by(WorkerHeartbeat.last_seen_at.desc())
                .limit(MAX_WORKERS_LISTED)
            )
        ).all()
    except Exception as e:  # unreadable store: unknown, never recovery
        log.warning("worker_stale.no_data: %s", type(e).__name__)
        return WorkerStaleEvaluation(
            decision="no_data",
            worker_status="unknown",
            stale_after_seconds=STALE_AFTER_SECONDS,
            last_seen_at=None,
            last_seen_age_seconds=None,
            alive_count=0,
            stale_count=0,
            alert=None,
            resolved=False,
        )
    summary = summarise_heartbeats(list(rows), now=reference)
    base = {
        "worker_status": summary["status"],
        "stale_after_seconds": summary["stale_after_seconds"],
        "last_seen_at": summary["last_seen_at"],
        "last_seen_age_seconds": summary["last_seen_age_seconds"],
        "alive_count": summary["alive_count"],
        "stale_count": summary["stale_count"],
    }
    if summary["status"] == "never_seen":
        return WorkerStaleEvaluation(
            decision="never_seen", alert=None, resolved=False, **base
        )
    if summary["status"] == "alive":
        resolved = await resolve_alert(
            db, alert_key=WORKER_STALE_ALERT_KEY, now=reference
        )
        return WorkerStaleEvaluation(
            decision="resolved", alert=None, resolved=resolved, **base
        )
    age = summary["last_seen_age_seconds"]
    details: dict[str, Any] = {
        "worker_status": summary["status"],
        "stale_after_seconds": summary["stale_after_seconds"],
        "heartbeat_interval_seconds": summary["heartbeat_interval_seconds"],
        "last_seen_at": summary["last_seen_at"],
        "last_seen_age_seconds": age,
        "alive_count": summary["alive_count"],
        "stale_count": summary["stale_count"],
        "workers": [
            {
                "worker_name": worker["worker_name"],
                "hostname": worker["hostname"],
                "pid": worker["pid"],
                "version": worker["version"],
                "last_seen_at": worker["last_seen_at"],
                "age_seconds": worker["age_seconds"],
                "state": worker["state"],
            }
            for worker in summary["workers"]
        ],
    }
    row = await upsert_alert(
        db,
        alert_key=WORKER_STALE_ALERT_KEY,
        kind=OperationalAlertKind.WORKER_STALE,
        severity="high",
        summary=(
            f"Background worker heartbeat is stale: last seen "
            f"{age:.0f} seconds ago, beyond the "
            f"{STALE_AFTER_SECONDS}-second threshold. Scheduled "
            "workflows and webhook delivery are not running."
        ),
        details=details,
        now=reference,
    )
    return WorkerStaleEvaluation(
        decision="firing", alert=alert_dict(row), resolved=False, **base
    )


async def evaluate_security_unacknowledged(
    db: AsyncSession,
    *,
    now: Optional[datetime] = None,
    threshold_hours: int = SECURITY_UNACKNOWLEDGED_AFTER_HOURS,
) -> SecurityUnacknowledgedEvaluation:
    """Evaluate aged unacknowledged security events; flush only.

    Counts ``open`` high/critical events created strictly more than
    ``threshold_hours`` ago (acknowledged and resolved events never
    count, at any age). Any aged event upserts the
    ``security_unacknowledged`` alert — severity critical when an
    aged critical event is present, otherwise high — with exact
    counts by severity, the oldest age, and the oldest event ids
    capped at :data:`SECURITY_EVENT_IDS_CAP`. No title, description,
    actor, address or payload is recorded. None aged resolves the
    alert; an unreadable store fires and resolves nothing.
    """
    reference = now or _now()
    cutoff = reference - timedelta(hours=threshold_hours)
    try:
        events = (
            await db.scalars(
                select(SecurityEvent)
                .where(
                    SecurityEvent.status == SecurityEventStatus.OPEN,
                    SecurityEvent.severity.in_(SECURITY_AGED_SEVERITIES),
                    SecurityEvent.created_at < cutoff,
                )
                .order_by(SecurityEvent.created_at.asc())
            )
        ).all()
    except Exception as e:  # unreadable store: unknown, never recovery
        log.warning("security_unacknowledged.no_data: %s", type(e).__name__)
        return SecurityUnacknowledgedEvaluation(
            decision="no_data",
            threshold_hours=threshold_hours,
            aged_count=None,
            counts_by_severity={},
            oldest_age_hours=None,
            alert=None,
            resolved=False,
        )
    if not events:
        resolved = await resolve_alert(
            db, alert_key=SECURITY_UNACKNOWLEDGED_ALERT_KEY, now=reference
        )
        return SecurityUnacknowledgedEvaluation(
            decision="resolved",
            threshold_hours=threshold_hours,
            aged_count=0,
            counts_by_severity={},
            oldest_age_hours=None,
            alert=None,
            resolved=resolved,
        )
    tallies: dict[str, int] = {}
    for event in events:
        tallies[event.severity] = tallies.get(event.severity, 0) + 1
    counts = {
        severity: tallies[severity]
        for severity in SECURITY_AGED_SEVERITIES
        if severity in tallies
    }
    oldest_age_hours = round(
        max(0.0, (reference - events[0].created_at).total_seconds()) / 3600, 2
    )
    severity = "critical" if counts.get(SecuritySeverity.CRITICAL) else "high"
    event_ids = [str(event.id) for event in events[:SECURITY_EVENT_IDS_CAP]]
    details: dict[str, Any] = {
        "threshold_hours": threshold_hours,
        "aged_count": len(events),
        "counts_by_severity": counts,
        "oldest_created_at": events[0].created_at.isoformat(),
        "oldest_age_hours": oldest_age_hours,
        "event_ids": event_ids,
        "event_ids_truncated": len(events) > len(event_ids),
    }
    row = await upsert_alert(
        db,
        alert_key=SECURITY_UNACKNOWLEDGED_ALERT_KEY,
        kind=OperationalAlertKind.SECURITY_UNACKNOWLEDGED,
        severity=severity,
        summary=(
            f"{len(events)} high/critical security event(s) have been "
            f"open and unacknowledged for over {threshold_hours} hours "
            f"(oldest {oldest_age_hours:.1f} hours)."
        ),
        details=details,
        now=reference,
    )
    return SecurityUnacknowledgedEvaluation(
        decision="firing",
        threshold_hours=threshold_hours,
        aged_count=len(events),
        counts_by_severity=counts,
        oldest_age_hours=oldest_age_hours,
        alert=alert_dict(row),
        resolved=False,
    )


async def evaluate_backup_stale(
    db: AsyncSession, *, now: Optional[datetime] = None
) -> BackupStaleEvaluation:
    """Evaluate recorded-backup staleness; flush, caller commits.

    Reuses ``backup_record_summary`` so the alert and the console
    backup panel can never disagree about what stale means. A
    latest attempt that failed, or a last success older than the
    shared threshold, upserts the single ``backup_stale`` alert at
    severity high with the record status and last-success age (no
    location label, path or error detail is recorded). A fresh
    success resolves it. Never-recorded and unreadable leave any
    existing alert exactly as it is (see module docstring).
    """
    # Local import: the platform-admin package pulls in console
    # services; importing it at module load would cycle back here
    # through the alert routes.
    from app.services.platform_admin.backup_records import backup_record_summary

    reference = now or _now()
    summary = await backup_record_summary(db, now=reference)
    base = {
        "record_status": summary["record_status"],
        "stale_after_hours": summary["stale_after_hours"],
        "last_success_age_hours": summary["last_success_age_hours"],
        "backup_stale": summary["backup_stale"],
    }
    if summary["record_status"] == "never_recorded":
        return BackupStaleEvaluation(
            decision="never_recorded", alert=None, resolved=False, **base
        )
    if summary["record_status"] == "unknown":
        return BackupStaleEvaluation(
            decision="no_data", alert=None, resolved=False, **base
        )
    if summary["record_status"] == "ok":
        resolved = await resolve_alert(
            db, alert_key=BACKUP_STALE_ALERT_KEY, now=reference
        )
        return BackupStaleEvaluation(
            decision="resolved", alert=None, resolved=resolved, **base
        )
    age = summary["last_success_age_hours"]
    if summary["record_status"] == "failed":
        message = "The latest recorded backup attempt failed" + (
            f"; the last successful backup is {age:.1f} hours old."
            if age is not None
            else "; no successful backup has been recorded."
        )
    else:
        message = (
            f"Last successful recorded backup is {age:.1f} hours old, "
            f"beyond the {summary['stale_after_hours']:g}-hour "
            "staleness threshold."
        )
    details: dict[str, Any] = {
        "record_status": summary["record_status"],
        "stale_after_hours": summary["stale_after_hours"],
        "last_success_age_hours": age,
        "backup_stale": summary["backup_stale"],
        "recording_configured": summary["recording_configured"],
    }
    row = await upsert_alert(
        db,
        alert_key=BACKUP_STALE_ALERT_KEY,
        kind=OperationalAlertKind.BACKUP_STALE,
        severity="high",
        summary=message,
        details=details,
        now=reference,
    )
    return BackupStaleEvaluation(
        decision="firing", alert=alert_dict(row), resolved=False, **base
    )


async def evaluate_stale_signals(
    db: AsyncSession, *, now: Optional[datetime] = None
) -> StaleSignalsEvaluation:
    """Run every stale-signal evaluation; flush, caller commits.

    Each condition decides independently: one firing, resolving or
    reporting no data never changes another condition's alert.
    """
    reference = now or _now()
    worker = await evaluate_worker_stale(db, now=reference)
    security = await evaluate_security_unacknowledged(db, now=reference)
    backup = await evaluate_backup_stale(db, now=reference)
    return StaleSignalsEvaluation(
        worker_stale=worker,
        security_unacknowledged=security,
        backup_stale=backup,
    )
