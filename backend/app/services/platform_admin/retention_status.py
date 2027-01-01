"""Retention status for operational records, for the console.

The worker deletes operational records past their retention window once
a day (``app.services.ops_service.prune_retention``); until now an
operator could not see the windows, how much is waiting for the next
pass, or whether anything is far past its window. This module reports
exactly that, counting with the same target definitions the prune pass
deletes by (``retention_targets``), so the figures cannot drift from
the deletion rule.

Honest limits, stated in the response as well as here:

- Operational records only. Customer and business data is never pruned
  by this pass and is not counted here; account export/deletion is a
  separate control.
- Pending or processing webhook-outbox rows are undelivered work and
  are never pruned, however old; only completed and failed rows appear.
- "Awaiting prune" means past the window at ``generated_at``. The pass
  runs daily, so a small backlog between passes is normal; a backlog
  whose oldest record is well past the window means the worker pass is
  not running.
- The latest recorded prune pass is reported from
  ``retention_prune_runs`` (migration ``0101``): the pass records
  itself in the same transaction as its deletes, so a recorded run
  always removed what it counts. A failed pass records nothing and
  passes before recording existed were log-only, so ``last_prune``
  is ``None`` until the first recorded pass — stated as not recorded
  yet, never guessed — and an ageing latest run means passes are
  failing or the worker is down.
- This view deletes nothing. There is no prune-now control; deletion
  stays with the scheduled worker pass.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.operations import RetentionPruneRun
from app.services.ops_service import retention_targets


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    # Retention timestamps are written in UTC; a naive value from a
    # driver that drops the offset is still UTC, never local time.
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


async def retention_status(
    session: AsyncSession, *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Per-target window, totals and backlog at one shared moment.

    One aggregate query per target (total rows in the target's row set,
    rows past the cutoff, oldest timestamp in the set). The caller is
    responsible for platform-admin authorisation and audit logging;
    row-level security admits the reads through the service context
    stamped after that check.
    """
    moment = now or datetime.now(timezone.utc)
    targets: list[dict[str, Any]] = []
    for target in retention_targets():
        cutoff = target.cutoff(moment)
        row = (
            await session.execute(
                select(
                    func.count(),
                    func.coalesce(
                        func.sum(case((target.timestamp < cutoff, 1), else_=0)),
                        0,
                    ),
                    func.min(target.timestamp),
                ).where(*target.conditions)
            )
        ).one()
        total, eligible, oldest = int(row[0] or 0), int(row[1] or 0), row[2]
        targets.append(
            {
                "key": target.key,
                "label": target.label,
                "window_days": target.window_days,
                "cutoff_at": cutoff.isoformat(),
                "total_records": total,
                "eligible_records": eligible,
                "oldest_record_at": _iso(oldest),
                "state": "awaiting_prune" if eligible > 0 else "within_window",
            }
        )

    latest = (
        await session.execute(
            select(RetentionPruneRun)
            .order_by(RetentionPruneRun.finished_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    last_prune = (
        None
        if latest is None
        else {
            "started_at": _iso(latest.started_at),
            "finished_at": _iso(latest.finished_at),
            "total_removed": int(latest.total_removed or 0),
            "removed_counts": {
                str(key): int(value or 0)
                for key, value in (latest.removed_counts or {}).items()
            },
        }
    )

    return {
        "generated_at": moment.isoformat(),
        "last_prune": last_prune,
        "prune_interval_hours": 24,
        "targets": targets,
        "total_eligible_records": sum(t["eligible_records"] for t in targets),
        "targets_awaiting_prune": sum(
            1 for t in targets if t["state"] == "awaiting_prune"
        ),
        "notes": [
            "Operational records only: customer and business data is "
            "never pruned by this pass and is not counted here.",
            "Pending or processing webhook outbox rows are undelivered "
            "work and are never pruned, however old.",
            "Awaiting prune means past the window now; the worker pass "
            "runs daily, so a small backlog between passes is normal. "
            "An oldest record well past its window means the pass is "
            "not running.",
            "Only successful passes are recorded, in the same "
            "transaction as their deletes; a failed pass records "
            "nothing, so an ageing last recorded pass means passes "
            "are failing or the worker is down. Passes before "
            "recording existed were in the worker log only.",
            "This view deletes nothing; deletion stays with the "
            "scheduled daily worker pass.",
        ],
    }
