"""Background-worker heartbeat: liveness the admin console can trust.

The dedicated worker process (``backend/worker.py``) upserts one
``worker_heartbeats`` row per process identity (worker name + hostname
+ pid) every :data:`HEARTBEAT_INTERVAL_SECONDS`. The Super Admin
console reads the rows back and reports honest states only:

- ``alive`` — a heartbeat arrived within :data:`STALE_AFTER_SECONDS`;
- ``stale`` — heartbeats exist but none is recent (worker stopped,
  crashed or lost database access after its last successful write);
- ``never_seen`` — no heartbeat has ever been recorded (worker not
  deployed yet, or this build has not run since the table landed).

Nothing here ever reports a worker operational without a recent row.
Writes are fail-open: the worker loop catches every failure, so a
heartbeat problem (database down, table not migrated yet) can never
stop scheduled workflows or webhook delivery. Reads are defensive in
the same style as the rest of the console snapshot: a failed query
reports ``never_seen`` with an explanatory note rather than raising
into the console request. No new environment variable is involved;
the interval and staleness threshold are constants shared by the
writer and the reader so they cannot drift apart.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.operations import WorkerHeartbeat

log = logging.getLogger("app.worker_heartbeat")

#: The one background worker process this deployment runs.
WORKER_NAME = "background-worker"

#: How often the worker writes its heartbeat.
HEARTBEAT_INTERVAL_SECONDS = 30

#: A heartbeat older than this (three missed writes) is stale.
STALE_AFTER_SECONDS = 90

#: Rows not seen for this long are pruned by the writer, so restarted
#: processes (new pid each time) do not accumulate forever.
PRUNE_AFTER_DAYS = 7

#: Console lists at most this many worker rows, most recent first.
MAX_WORKERS_LISTED = 20


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def record_heartbeat(
    session: AsyncSession,
    *,
    worker_name: str = WORKER_NAME,
    hostname: str,
    pid: int,
    version: Optional[str],
    started_at: datetime,
    now: Optional[datetime] = None,
) -> WorkerHeartbeat:
    """Upsert this process's heartbeat row and prune long-dead rows.

    Caller owns the transaction (the worker loop commits). Identity is
    (worker_name, hostname, pid): a restarted process normally gets a
    new pid and therefore a new row, while a pid reused after a long
    gap updates ``started_at`` to the new process start so the console
    never shows a start time from a previous incarnation.
    """
    reference = now or _now()
    row = await session.scalar(
        select(WorkerHeartbeat).where(
            WorkerHeartbeat.worker_name == worker_name,
            WorkerHeartbeat.hostname == hostname,
            WorkerHeartbeat.pid == pid,
        )
    )
    if row is None:
        row = WorkerHeartbeat(
            worker_name=worker_name,
            hostname=hostname,
            pid=pid,
            version=version,
            started_at=started_at,
            last_seen_at=reference,
            heartbeat_count=1,
        )
        session.add(row)
    else:
        row.version = version
        row.started_at = started_at
        row.last_seen_at = reference
        row.heartbeat_count = (row.heartbeat_count or 0) + 1
    # Prune rows silent for over a week (old pids from past restarts).
    # Best-effort within the same transaction; the heartbeat itself is
    # the point, and the next write retries the prune.
    await session.execute(
        delete(WorkerHeartbeat).where(
            WorkerHeartbeat.last_seen_at < reference - timedelta(days=PRUNE_AFTER_DAYS)
        )
    )
    await session.flush()
    return row


def summarise_heartbeats(
    rows: list[WorkerHeartbeat], *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Honest worker status from heartbeat rows (pure, testable)."""
    reference = now or _now()
    workers: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda r: r.last_seen_at, reverse=True)[
        :MAX_WORKERS_LISTED
    ]:
        age_seconds = max(0.0, (reference - row.last_seen_at).total_seconds())
        workers.append(
            {
                "worker_name": row.worker_name,
                "hostname": row.hostname,
                "pid": row.pid,
                "version": row.version,
                "started_at": row.started_at.isoformat() if row.started_at else None,
                "last_seen_at": row.last_seen_at.isoformat(),
                "age_seconds": round(age_seconds, 1),
                "state": "alive" if age_seconds <= STALE_AFTER_SECONDS else "stale",
                "heartbeat_count": row.heartbeat_count,
            }
        )
    alive = sum(1 for w in workers if w["state"] == "alive")
    stale = len(workers) - alive
    if not workers:
        status = "never_seen"
        note = (
            "No worker heartbeat has been recorded yet. The background "
            "worker writes one every "
            f"{HEARTBEAT_INTERVAL_SECONDS} seconds once this build is "
            "deployed and the worker process is running; until then its "
            "state is unknown, not operational."
        )
    elif alive:
        status = "alive"
        note = (
            f"Heartbeat received within the last {STALE_AFTER_SECONDS} "
            "seconds. A heartbeat proves the worker process and its "
            "database connection are up; individual loops are watched "
            "inside the worker and a dead loop restarts the process."
        )
    else:
        status = "stale"
        note = (
            f"No heartbeat for over {STALE_AFTER_SECONDS} seconds: the "
            "worker has stopped, crashed or lost database access since "
            "its last recorded heartbeat. Scheduled workflows and "
            "webhook delivery are not running until it recovers."
        )
    return {
        "status": status,
        "note": note,
        "heartbeat_interval_seconds": HEARTBEAT_INTERVAL_SECONDS,
        "stale_after_seconds": STALE_AFTER_SECONDS,
        "alive_count": alive,
        "stale_count": stale,
        "last_seen_at": workers[0]["last_seen_at"] if workers else None,
        "last_seen_age_seconds": workers[0]["age_seconds"] if workers else None,
        "workers": workers,
    }


async def worker_status_summary(
    session: AsyncSession, *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Console worker section; a failed read is unknown, never success."""
    try:
        rows = (
            await session.scalars(
                select(WorkerHeartbeat)
                .order_by(WorkerHeartbeat.last_seen_at.desc())
                .limit(MAX_WORKERS_LISTED)
            )
        ).all()
    except Exception as e:  # defensive: one bad table must not 500 the console
        log.warning("worker heartbeat query failed: %s", type(e).__name__)
        summary = summarise_heartbeats([], now=now)
        summary["note"] = (
            "Worker heartbeats could not be read from the database, so "
            "the worker state is unknown. " + summary["note"]
        )
        return summary
    return summarise_heartbeats(list(rows), now=now)
