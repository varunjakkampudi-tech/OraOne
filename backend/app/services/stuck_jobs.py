"""Sweep for work that stopped making progress.

Documents, crawls and integration syncs run as background tasks. If the
process holding one dies (deploy, crash, restart), its row stays in a
non-terminal state forever and the dashboard shows it as still running.
This sweep, run periodically by the worker, moves such rows to an honest
state:

* **Documents** stuck ``pending``/``processing`` are re-queued for
  processing up to ``MAX_DOCUMENT_RETRIES`` times, then marked ``failed``
  with the reason recorded.
* **Crawls** whose heartbeat went stale are ``paused`` (frontier kept, so
  the owner can resume) and their website follows. Crawls stuck ``queued``
  are handed back for one re-run attempt.
* **Syncs** stuck ``running`` are ``failed`` with the reason recorded and
  the integration marked ``error``. Syncs stuck ``queued`` are handed back
  for one re-run attempt.

The sweep only *claims* re-runs (throttling itself via the row's
timestamps); the worker spawns the actual tasks after committing, so a
sweep that rolls back never starts duplicate work.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.crawl_job import CrawlJob, CrawlJobStatus
from app.database.models.document import Document, DocumentStatus
from app.database.models.integration import Integration, IntegrationStatus
from app.database.models.sync_job import SyncJob, SyncJobStatus
from app.database.models.website import Website, WebsiteStatus

log = logging.getLogger("app.stuck_jobs")

DOCUMENT_STALE_AFTER = timedelta(minutes=45)
CRAWL_STALE_AFTER = timedelta(minutes=30)
SYNC_STALE_AFTER = timedelta(minutes=60)
QUEUED_STALE_AFTER = timedelta(minutes=30)
MAX_DOCUMENT_RETRIES = 2
BATCH_LIMIT = 50

_ACTIVE_CRAWL = (
    CrawlJobStatus.crawling,
    CrawlJobStatus.extracting,
    CrawlJobStatus.embedding,
)


@dataclass
class SweepResult:
    documents_requeued: list[uuid.UUID] = field(default_factory=list)
    documents_failed: int = 0
    crawls_paused: int = 0
    crawls_requeued: list[uuid.UUID] = field(default_factory=list)
    syncs_failed: int = 0
    # (integration_id, job_id) pairs for the worker to re-run.
    syncs_requeued: list[tuple[uuid.UUID, uuid.UUID]] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {
            "documents_requeued": len(self.documents_requeued),
            "documents_failed": self.documents_failed,
            "crawls_paused": self.crawls_paused,
            "crawls_requeued": len(self.crawls_requeued),
            "syncs_failed": self.syncs_failed,
            "syncs_requeued": len(self.syncs_requeued),
        }

    def any(self) -> bool:
        return any(self.counts().values())


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _stale(since: Optional[datetime], now: datetime, after: timedelta) -> bool:
    moment = _aware(since)
    return moment is not None and moment <= now - after


async def _sweep_documents(
    session: AsyncSession, now: datetime, result: SweepResult
) -> None:
    rows = (
        await session.scalars(
            select(Document)
            .where(
                Document.status.in_([DocumentStatus.pending, DocumentStatus.processing])
            )
            .where(Document.deleted_at.is_(None))
            .order_by(Document.updated_at.asc())
            .limit(BATCH_LIMIT)
            .with_for_update(skip_locked=True, of=Document)
        )
    ).all()
    for doc in rows:
        since = doc.processing_started_at or doc.updated_at
        if doc.status == DocumentStatus.pending:
            since = doc.updated_at
        if not _stale(since, now, DOCUMENT_STALE_AFTER):
            continue
        meta = dict(doc.doc_metadata or {})
        retries = int(meta.get("sweep_retries") or 0)
        if retries >= MAX_DOCUMENT_RETRIES:
            doc.status = DocumentStatus.failed
            doc.processing_completed_at = now
            doc.processing_error = (
                "Processing timed out repeatedly and was stopped. "
                "Re-upload or reprocess the document to try again."
            )
            result.documents_failed += 1
            log.warning("stuck_document_failed document=%s retries=%s", doc.id, retries)
            continue
        meta["sweep_retries"] = retries + 1
        doc.doc_metadata = meta
        doc.status = DocumentStatus.pending
        doc.processing_started_at = None
        doc.processing_error = None
        # Touch updated_at so the next sweep waits a full stale window
        # before claiming this document again.
        doc.updated_at = now
        result.documents_requeued.append(doc.id)
        log.info("stuck_document_requeued document=%s attempt=%s", doc.id, retries + 1)


async def _sweep_crawls(
    session: AsyncSession, now: datetime, result: SweepResult
) -> None:
    rows = (
        await session.scalars(
            select(CrawlJob)
            .where(CrawlJob.status.in_([*_ACTIVE_CRAWL, CrawlJobStatus.queued]))
            .order_by(CrawlJob.updated_at.asc())
            .limit(BATCH_LIMIT)
            .with_for_update(skip_locked=True, of=CrawlJob)
        )
    ).all()
    for job in rows:
        if job.status == CrawlJobStatus.queued:
            since = job.heartbeat_at or job.created_at
            if _stale(since, now, QUEUED_STALE_AFTER):
                # Claim the re-run; heartbeat throttles the next claim.
                job.heartbeat_at = now
                result.crawls_requeued.append(job.id)
                log.info("stuck_crawl_requeued job=%s", job.id)
            continue
        since = job.heartbeat_at or job.started_at or job.updated_at
        if not _stale(since, now, CRAWL_STALE_AFTER):
            continue
        job.status = CrawlJobStatus.paused
        job.error = (
            "Crawl stopped making progress and was paused. "
            "Resume it to continue from where it stopped."
        )
        website = await session.get(Website, job.website_id)
        if website is not None and website.status == WebsiteStatus.crawling:
            website.status = WebsiteStatus.paused
            website.error = job.error
        result.crawls_paused += 1
        log.warning("stuck_crawl_paused job=%s", job.id)


async def _sweep_syncs(
    session: AsyncSession, now: datetime, result: SweepResult
) -> None:
    rows = (
        await session.scalars(
            select(SyncJob)
            .where(SyncJob.status.in_([SyncJobStatus.running, SyncJobStatus.queued]))
            .order_by(SyncJob.updated_at.asc())
            .limit(BATCH_LIMIT)
            .with_for_update(skip_locked=True, of=SyncJob)
        )
    ).all()
    for job in rows:
        if job.status == SyncJobStatus.queued:
            since = job.started_at or job.created_at
            if _stale(since, now, QUEUED_STALE_AFTER):
                # Claim the re-run; started_at throttles the next claim and
                # is overwritten when the sync actually starts.
                job.started_at = now
                result.syncs_requeued.append((job.integration_id, job.id))
                log.info("stuck_sync_requeued job=%s", job.id)
            continue
        since = job.started_at or job.updated_at
        if not _stale(since, now, SYNC_STALE_AFTER):
            continue
        job.status = SyncJobStatus.failed
        job.finished_at = now
        job.error_message = (
            "Sync timed out and was stopped. Run the sync again to retry."
        )
        integration = await session.get(Integration, job.integration_id)
        if integration is not None and integration.status == IntegrationStatus.syncing:
            integration.status = IntegrationStatus.error
            integration.last_error = job.error_message
        result.syncs_failed += 1
        log.warning("stuck_sync_failed job=%s", job.id)


async def sweep_stuck(
    session: AsyncSession, *, now: Optional[datetime] = None
) -> SweepResult:
    """One sweep pass. The caller commits, then spawns the re-queued work."""
    moment = _aware(now) or datetime.now(timezone.utc)
    result = SweepResult()
    await _sweep_documents(session, moment, result)
    await _sweep_crawls(session, moment, result)
    await _sweep_syncs(session, moment, result)
    await session.flush()
    return result
