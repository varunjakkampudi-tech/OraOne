"""Periodic operational-alert evaluation with operator paging.

One pass evaluates every condition (error-rate breach, latency
breach, stale worker, unacknowledged security events, stale or
failed recorded backup), commits the
recorded alert state, then pages the operator about transitions
(:mod:`app.services.operator_paging`). The same pass backs the Super
Admin ``evaluate-all`` endpoint, so manual and scheduled evaluation
behave identically.

Scheduling: :func:`start_alert_evaluation` runs the pass every
``ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS`` (default five minutes)
in both the dedicated background worker and each API process.
Running it in more than one process is deliberate — the worker
cannot report its own death, so an API process must be able to
evaluate ``worker_stale`` — and safe: a PostgreSQL advisory lock
admits one runner per pass across every process, and the others skip
that pass. Paging claims are committed before sending, so even a
manual evaluation racing a scheduled one cannot double-page within
the cooldown.

Fail-closed: a failed pass is logged by exception type and retried
on the next interval; evaluators themselves never fire or resolve
on unreadable data. Nothing here pages on a schedule of its own —
paging follows transitions and the paging cooldown only.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.operational_alerts import (
    evaluate_error_rate_breach,
    evaluate_latency_breach,
)
from app.services.operator_paging import (
    Sender,
    page_alert_transitions,
    snapshot_alerts,
)
from app.services.stale_signal_alerts import evaluate_stale_signals

log = logging.getLogger("app.alert_evaluation")

INTERVAL_ENV = "ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS"

#: Five minutes: fast enough that a breaching error rate or a dead
#: worker pages within minutes, slow enough that the bucket/heartbeat
#: reads are negligible load. The error-rate window is hourly
#: buckets, so a shorter interval would only re-read the same data.
DEFAULT_INTERVAL_SECONDS = 5 * 60
MIN_INTERVAL_SECONDS = 60
MAX_INTERVAL_SECONDS = 60 * 60

#: Advisory-lock identity for the single scheduled runner.
_LOCK_KEY = "oraone:alert-evaluation"

_task: Optional[asyncio.Task] = None


def interval_seconds_from_env(env: Optional[Mapping[str, str]] = None) -> int:
    """Evaluation interval, clamped; invalid values use the default."""
    source = os.environ if env is None else env
    raw = (source.get("ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS") or "").strip()
    if not raw:
        return DEFAULT_INTERVAL_SECONDS
    try:
        value = int(raw)
    except ValueError:
        log.warning("alert evaluation interval is not a number; using default")
        return DEFAULT_INTERVAL_SECONDS
    return max(MIN_INTERVAL_SECONDS, min(MAX_INTERVAL_SECONDS, value))


async def evaluate_all_alerts(
    db: AsyncSession,
    *,
    now: Optional[datetime] = None,
    sender: Optional[Sender] = None,
) -> dict[str, Any]:
    """Evaluate every condition, commit, then page transitions.

    Returns every decision plus paging outcomes. The caller owns
    the session; this function commits (evaluation first, paging
    records after) so a page is never sent for rolled-back state.
    """
    reference = now or datetime.now(timezone.utc)
    before = await snapshot_alerts(db)
    error_rate = await evaluate_error_rate_breach(db, now=reference)
    latency = await evaluate_latency_breach(db, now=reference)
    stale_signals = await evaluate_stale_signals(db, now=reference)
    await db.commit()
    outcomes = await page_alert_transitions(
        db, before=before, now=reference, sender=sender
    )
    return {
        "error_rate_breach": error_rate.to_dict(),
        "latency_breach": latency.to_dict(),
        **stale_signals.to_dict(),
        "paging": [outcome.to_dict() for outcome in outcomes],
    }


def _is_postgresql(db: AsyncSession) -> bool:
    bind = getattr(db, "bind", None)
    dialect = getattr(bind, "dialect", None)
    return getattr(dialect, "name", None) == "postgresql"


async def run_scheduled_evaluation(
    db: AsyncSession,
    *,
    now: Optional[datetime] = None,
    sender: Optional[Sender] = None,
) -> Optional[dict[str, Any]]:
    """One scheduled pass under the single-runner advisory lock.

    Returns the pass result, or ``None`` when another process holds
    the lock and this pass is skipped. The lock is session-scoped so
    it survives the commits inside the pass, and is always released.
    On non-PostgreSQL sessions (unit tests) there is one runner by
    construction and no lock is taken.
    """
    if not _is_postgresql(db):
        return await evaluate_all_alerts(db, now=now, sender=sender)
    acquired = await db.scalar(
        text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"),
        {"key": _LOCK_KEY},
    )
    if not acquired:
        await db.rollback()
        log.info("alert evaluation skipped: another runner holds the lock")
        return None
    try:
        return await evaluate_all_alerts(db, now=now, sender=sender)
    finally:
        try:
            await db.execute(
                text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"),
                {"key": _LOCK_KEY},
            )
            await db.commit()
        except Exception as exc:  # noqa: BLE001 - session close releases it anyway
            log.warning("alert evaluation lock release failed: %s", type(exc).__name__)


async def _loop() -> None:
    from app.database import session as db_session
    from app.database.rls import service_session
    from app.database.session import init_engine

    # Small initial delay so process startup completes first; the
    # first pass then runs one interval in, not during boot.
    while True:
        await asyncio.sleep(interval_seconds_from_env())
        try:
            if db_session.AsyncSessionLocal is None:
                init_engine()
            async with service_session(
                db_session.AsyncSessionLocal, reason="alert_evaluation"
            ) as session:
                result = await run_scheduled_evaluation(session)
            if result is not None:
                decisions = {
                    key: result[key]["decision"]
                    for key in (
                        "error_rate_breach",
                        "latency_breach",
                        "worker_stale",
                        "security_unacknowledged",
                        "backup_stale",
                    )
                }
                log.info("alert evaluation complete %s", decisions)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - a failed pass must not stop the loop
            # Exception type only: text can carry provider/tenant data.
            log.warning("alert evaluation failed: %s", type(exc).__name__)


def _log_loop_death(task: asyncio.Task) -> None:
    if task.cancelled():
        return
    failure = task.exception()
    if failure is not None:
        log.error("alert evaluation loop died (%s)", type(failure).__name__)


def start_alert_evaluation() -> Optional[asyncio.Task]:
    """Launch the periodic evaluation loop once (idempotent).

    Returns the loop task so the owning process can watch it
    (``backend/worker.py`` restarts if it dies), or ``None`` when no
    event loop is running and nothing was started.
    """
    global _task
    if _task is not None and not _task.done():
        return _task
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        log.warning("no running event loop; alert evaluation not started")
        return None
    _task = loop.create_task(_loop(), name="alert-evaluation")
    _task.add_done_callback(_log_loop_death)
    log.info("alert evaluation started (interval %ss)", interval_seconds_from_env())
    return _task


async def stop_alert_evaluation() -> None:
    """Cancel the evaluation loop and wait for it to unwind."""
    global _task
    if _task is None or _task.done():
        _task = None
        return
    _task.cancel()
    try:
        await _task
    except asyncio.CancelledError:
        pass
    _task = None
    log.info("alert evaluation stopped")
