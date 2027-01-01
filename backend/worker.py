"""Dedicated process for scheduled workflows and webhook outbox delivery.

HTTP workers must not own these loops: a Gunicorn deployment can run multiple
HTTP processes, while this process is intentionally deployed as one Compose
service and uses database row locks for safe claims.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

from app.database import session as db_session
from app.database.session import dispose_engine, init_engine
from app.services import escalation_service, stuck_jobs
from app.services.analytics_service.daily_report_email import (
    deliver_due_daily_reports,
)
from app.services.ops_service import APP_VERSION, prune_retention
from app.services.webhook_outbox import start_outbox_worker, stop_outbox_worker
from app.services.worker_heartbeat import (
    HEARTBEAT_INTERVAL_SECONDS,
    record_heartbeat,
)
from app.services.alert_evaluation import (
    start_alert_evaluation,
    stop_alert_evaluation,
)
from app.services.workflow_scheduler import start_scheduler, stop_scheduler
from app.database.rls import service_session


PRUNE_INTERVAL_SECONDS = 24 * 60 * 60
ESCALATION_INTERVAL_SECONDS = 60
SWEEP_INTERVAL_SECONDS = 5 * 60
DAILY_REPORT_INTERVAL_SECONDS = 60 * 60


async def _deliver_escalations(stop_event: asyncio.Event) -> None:
    """Email the team about unanswered questions, retrying failed sends."""
    log = logging.getLogger("app.worker")
    while not stop_event.is_set():
        try:
            async with service_session(
                db_session.AsyncSessionLocal, reason="worker_escalations"
            ) as session:
                counts = await escalation_service.deliver_due(session)
                await session.commit()
            if any(counts.values()):
                log.info("escalations_delivered %s", counts)
        except Exception:  # noqa: BLE001 - a failed pass must not stop the worker
            log.exception("escalation_delivery_failed")
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=ESCALATION_INTERVAL_SECONDS
            )
        except asyncio.TimeoutError:
            continue


async def _sweep_stuck_jobs(stop_event: asyncio.Event) -> None:
    """Recover documents/crawls/syncs whose background task died with a process."""
    log = logging.getLogger("app.worker")
    while not stop_event.is_set():
        try:
            async with service_session(
                db_session.AsyncSessionLocal, reason="worker_stuck_sweep"
            ) as session:
                result = await stuck_jobs.sweep_stuck(session)
                await session.commit()
            if result.any():
                log.info("stuck_jobs_swept %s", result.counts())
            # Spawn re-runs only after the claim committed, so a rolled-back
            # sweep never starts duplicate work. Imports are local: these
            # pull in the crawler/connector stacks.
            if result.documents_requeued:
                from app.services.document_processing import process_document

                for document_id in result.documents_requeued:
                    asyncio.create_task(process_document(document_id))
            if result.crawls_requeued:
                from app.services.website_crawler import run_crawl

                for job_id in result.crawls_requeued:
                    asyncio.create_task(run_crawl(job_id))
            if result.syncs_requeued:
                from app.database.models.sync_job import SyncTrigger
                from app.services.sync_service import run_sync

                for integration_id, job_id in result.syncs_requeued:
                    asyncio.create_task(
                        run_sync(
                            integration_id,
                            trigger=SyncTrigger.scheduled,
                            job_id=job_id,
                        )
                    )
        except Exception:  # noqa: BLE001 - a failed pass must not stop the worker
            log.exception("stuck_jobs_sweep_failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=SWEEP_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            continue


async def _deliver_daily_reports(stop_event: asyncio.Event) -> None:
    """Email opted-in owners yesterday's results at 08:00 their time.

    Hourly passes are safe: sends are idempotent per organization, report
    date and address, and sent addresses are recorded, so a restart or a
    second pass never duplicates the email.
    """
    log = logging.getLogger("app.worker")
    while not stop_event.is_set():
        try:
            async with service_session(
                db_session.AsyncSessionLocal, reason="worker_daily_reports"
            ) as session:
                counts = await deliver_due_daily_reports(session)
                await session.commit()
            if counts.get("sent") or counts.get("failed"):
                log.info("daily_reports_delivered %s", counts)
        except Exception:  # noqa: BLE001 - a failed pass must not stop the worker
            log.exception("daily_report_delivery_failed")
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=DAILY_REPORT_INTERVAL_SECONDS
            )
        except asyncio.TimeoutError:
            continue


async def _prune_error_events_daily(stop_event: asyncio.Event) -> None:
    """Delete operational records past their retention period, once a day.

    Covers error events, terminal webhook-outbox rows, inbound-message
    receipts and API request logs (windows in ``ops_service``). Pending or
    processing outbox rows are undelivered work and are never pruned.
    Each successful pass records itself for the console in the same
    transaction as its deletes; a failed pass records nothing.
    """
    log = logging.getLogger("app.worker")
    while not stop_event.is_set():
        try:
            async with service_session(
                db_session.AsyncSessionLocal, reason="worker_prune_retention"
            ) as session:
                removed = await prune_retention(session)
            log.info("retention_pruned removed=%s", removed)
        except Exception:  # noqa: BLE001 - a failed prune must not stop the worker
            log.exception("retention_prune_failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=PRUNE_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            continue


async def _write_heartbeat(stop_event: asyncio.Event) -> None:
    """Record this process's liveness for the Super Admin console.

    Fail-open by design: every failure (database unreachable, heartbeat
    table not migrated yet) is logged by exception type only and retried
    on the next interval, so heartbeat problems can never stop the
    scheduler, webhook outbox or any other loop in this process. The
    console reports alive only while a heartbeat is recent, stale when
    writes stop, and never seen before the first successful write.
    """
    log = logging.getLogger("app.worker")
    started_at = datetime.now(timezone.utc)
    hostname = socket.gethostname()[:255]
    pid = os.getpid()
    while not stop_event.is_set():
        try:
            async with service_session(
                db_session.AsyncSessionLocal, reason="worker_heartbeat"
            ) as session:
                await record_heartbeat(
                    session,
                    hostname=hostname,
                    pid=pid,
                    version=APP_VERSION,
                    started_at=started_at,
                )
                await session.commit()
        except Exception as e:  # noqa: BLE001 - heartbeat must never stop the worker
            log.warning("worker_heartbeat_failed %s", type(e).__name__)
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=HEARTBEAT_INTERVAL_SECONDS
            )
        except asyncio.TimeoutError:
            continue


WATCH_INTERVAL_SECONDS = 10


async def _stop_if_a_loop_dies(
    stop_event: asyncio.Event,
    loop_tasks: list[tuple[str, asyncio.Task]],
) -> None:
    """Heartbeat: return on shutdown, or as soon as any watched loop dies.

    Every loop this process owns is watched by name — including the
    workflow scheduler and the webhook outbox drain, which used to run
    unwatched: if either died, the container stayed "healthy" (the process
    was alive) while scheduled workflows or webhook delivery silently
    stopped. A dead loop leaves the worker half-working, so returning here
    stops the process and the container restart policy brings it back with
    every loop running.
    """
    log = logging.getLogger("app.worker")
    while not stop_event.is_set():
        dead = [(name, task) for name, task in loop_tasks if task.done()]
        if dead:
            for name, task in dead:
                # Name + exception type only: exception text can carry
                # tenant data or provider details into the log.
                failure = (
                    "cancelled"
                    if task.cancelled()
                    else type(task.exception()).__name__
                    if task.exception() is not None
                    else "exited cleanly"
                )
                log.error(
                    "worker loop %s exited unexpectedly (%s); stopping for restart",
                    name,
                    failure,
                )
            stop_event.set()
            return
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=WATCH_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            continue


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    init_engine()
    stop_event = asyncio.Event()
    scheduler_task = start_scheduler()
    outbox_task = start_outbox_worker()
    # Periodic alert evaluation + operator paging. The same loop runs
    # in API processes under an advisory lock (one runner per pass),
    # so a dead worker is still evaluated by an API process.
    alert_task = start_alert_evaluation()
    if scheduler_task is None or outbox_task is None or alert_task is None:
        # In this process there is always a running loop, so a missing task
        # means a core loop never started. Fail the process (the restart
        # policy retries) instead of running without workflows/webhooks/alerts.
        logging.getLogger("app.worker").error(
            "a core worker loop did not start; stopping for restart"
        )
        stop_event.set()
    prune_task = asyncio.create_task(
        _prune_error_events_daily(stop_event), name="retention-prune"
    )
    escalation_task = asyncio.create_task(
        _deliver_escalations(stop_event), name="escalations"
    )
    sweep_task = asyncio.create_task(_sweep_stuck_jobs(stop_event), name="stuck-sweep")
    daily_report_task = asyncio.create_task(
        _deliver_daily_reports(stop_event), name="daily-reports"
    )
    heartbeat_task = asyncio.create_task(_write_heartbeat(stop_event), name="heartbeat")
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            # Windows event loops do not implement add_signal_handler.
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop_event.set))
    try:
        watched: list[tuple[str, asyncio.Task]] = [
            ("retention-prune", prune_task),
            ("escalations", escalation_task),
            ("stuck-sweep", sweep_task),
            ("daily-reports", daily_report_task),
            ("heartbeat", heartbeat_task),
        ]
        if scheduler_task is not None:
            watched.append(("workflow-scheduler", scheduler_task))
        if outbox_task is not None:
            watched.append(("webhook-outbox", outbox_task))
        if alert_task is not None:
            watched.append(("alert-evaluation", alert_task))
        await _stop_if_a_loop_dies(stop_event, watched)
    finally:
        stop_event.set()
        # Gather with return_exceptions: a loop that died (the case
        # _stop_if_a_loop_dies stops for) must not re-raise here and skip
        # the scheduler/outbox/engine cleanup below.
        results = await asyncio.gather(
            prune_task,
            escalation_task,
            sweep_task,
            daily_report_task,
            heartbeat_task,
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, Exception):
                logging.getLogger("app.worker").error("worker loop failed: %r", result)
        await stop_alert_evaluation()
        await stop_scheduler()
        await stop_outbox_worker()
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
