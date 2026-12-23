"""Dedicated process for scheduled workflows and webhook outbox delivery.

HTTP workers must not own these loops: a Gunicorn deployment can run multiple
HTTP processes, while this process is intentionally deployed as one Compose
service and uses database row locks for safe claims.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

from app.database import session as db_session
from app.database.session import dispose_engine, init_engine
from app.services import escalation_service, stuck_jobs
from app.services.analytics_service.daily_report_email import (
    deliver_due_daily_reports,
)
from app.services.ops_service import prune_error_events
from app.services.webhook_outbox import start_outbox_worker, stop_outbox_worker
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
    """Delete error records past their retention period, once a day."""
    log = logging.getLogger("app.worker")
    while not stop_event.is_set():
        try:
            async with service_session(
                db_session.AsyncSessionLocal, reason="worker_prune_error_events"
            ) as session:
                removed = await prune_error_events(session)
                await session.commit()
            log.info("error_events_pruned removed=%s", removed)
        except Exception:  # noqa: BLE001 - a failed prune must not stop the worker
            log.exception("error_events_prune_failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=PRUNE_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            continue


async def _stop_if_a_loop_dies(
    stop_event: asyncio.Event, loop_tasks: list[asyncio.Task]
) -> None:
    """Return when a shutdown is requested or any background loop has died.

    A dead loop leaves the worker half-working. Returning here stops the process,
    so the container restart policy brings it back with every loop running.
    """
    log = logging.getLogger("app.worker")
    while not stop_event.is_set():
        dead = [t for t in loop_tasks if t.done()]
        if dead:
            log.error("worker loop exited unexpectedly; stopping for restart")
            stop_event.set()
            return
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=10)
        except asyncio.TimeoutError:
            continue


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    init_engine()
    start_scheduler()
    start_outbox_worker()
    stop_event = asyncio.Event()
    prune_task = asyncio.create_task(_prune_error_events_daily(stop_event))
    escalation_task = asyncio.create_task(_deliver_escalations(stop_event))
    sweep_task = asyncio.create_task(_sweep_stuck_jobs(stop_event))
    daily_report_task = asyncio.create_task(_deliver_daily_reports(stop_event))
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            # Windows event loops do not implement add_signal_handler.
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop_event.set))
    try:
        await _stop_if_a_loop_dies(
            stop_event,
            [prune_task, escalation_task, sweep_task, daily_report_task],
        )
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
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, Exception):
                logging.getLogger("app.worker").error("worker loop failed: %r", result)
        await stop_scheduler()
        await stop_outbox_worker()
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
