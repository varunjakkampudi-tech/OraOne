"""Crawl engine state, logging and counter flushing."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.crawl_job import CrawlJob, CrawlJobStatus, CrawlLog
from app.services.website_crawler.safety import DEFAULT_TARGET
from app.database.rls import service_session

log = logging.getLogger("app.crawler")


async def _add_log(
    session: AsyncSession,
    job: CrawlJob,
    url: Optional[str],
    status: str,
    level: str,
    message: str,
) -> None:
    session.add(
        CrawlLog(
            job_id=job.id,
            website_id=job.website_id,
            url=(url or "")[:2048] or None,
            status=status[:40] if status else None,
            level=level,
            message=(message or "")[:4000] or None,
        )
    )


def _maker():
    """Return the async sessionmaker, initialising the engine on first use."""
    from app.database.session import AsyncSessionLocal, init_engine

    if AsyncSessionLocal is None:
        init_engine()
    from app.database.session import AsyncSessionLocal as Maker

    return Maker


class _Engine:
    """Shared, mutable state for one distributed crawl.

    All workers + the controller live in a single asyncio event loop, so plain
    Python attributes are safe to share without locks (mutations never span an
    ``await``). Each worker still owns its **own** DB session/connection — the
    frontier table is the only coordination point.
    """

    def __init__(
        self,
        *,
        website,
        job_id,
        mode,
        base,
        base_path,
        include,
        exclude,
        allowed,
        max_pages,
        max_depth,
        robots,
        robots_delay,
        politeness,
        render_js,
        max_workers,
    ):
        self.website = website
        self.job_id = job_id
        self.website_id = website.id
        self.org_id = website.organization_id
        self.mode = mode
        self.base = base
        self.base_path = base_path
        self.include = include
        self.exclude = exclude
        self.allowed = allowed
        self.max_pages = max_pages
        self.max_depth = max_depth
        self.robots = robots
        self.robots_delay = robots_delay  # seconds (robots Crawl-delay)
        self.politeness = politeness  # seconds (user crawl_delay_ms)
        self.render_js = render_js
        self.max_workers = max_workers
        # live, adaptive state
        self.target = min(DEFAULT_TARGET, max_workers)
        self.processed = 0  # pages fetched (counts to cap)
        self.inflight = 0
        self.chunks_total = 0
        self.recent: deque = deque(maxlen=40)  # (ok: bool, latency: float)
        self.host_last: dict[str, float] = {}
        self.control = CrawlJobStatus.crawling  # crawling | paused | cancelled
        self.stop = asyncio.Event()
        self.render_warned = False
        # Buffered counter deltas, flushed to the shared crawl_jobs row in a
        # short, single-row transaction (see ``_bump`` / ``_flush_counts``).
        # Holding the hot crawl_jobs row lock across a worker's whole batch —
        # alongside frontier/page row locks — caused cross-worker deadlocks.
        self._pending = {"completed": 0, "failed": 0, "skipped": 0, "chunks": 0}


async def _log(session, *, job_id, website_id, url, status, level, message) -> None:
    session.add(
        CrawlLog(
            job_id=job_id,
            website_id=website_id,
            url=(url or "")[:2048] or None,
            status=(status or "")[:40] or None,
            level=level,
            message=(message or "")[:4000] or None,
        )
    )


def _bump(engine: "_Engine", **deltas) -> None:
    """Buffer job counter increments in memory (no DB I/O, no locks).

    Mutations never span an ``await`` so this is safe to call from any worker
    on the shared engine without a lock. The buffered totals are written to the
    ``crawl_jobs`` row by :func:`_flush_counts`.
    """
    for key in ("completed", "failed", "skipped", "chunks"):
        if deltas.get(key):
            engine._pending[key] += deltas[key]


def _is_deadlock(err: BaseException) -> bool:
    """True if ``err`` wraps a Postgres deadlock (asyncpg DeadlockDetectedError)."""
    orig = getattr(err, "orig", None)
    name = type(orig).__name__ if orig is not None else type(err).__name__
    return "DeadlockDetected" in name or "deadlock detected" in str(err).lower()


async def _flush_counts(engine: "_Engine") -> None:
    """Flush buffered counter deltas to the shared ``crawl_jobs`` row.

    Runs in its **own** short-lived transaction that touches only the single
    job row — it never holds frontier/page locks — so concurrent flushes (even
    across processes) can only serialize, not deadlock. A deadlock-retry guard
    covers the rare contention with the controller's telemetry update; on final
    failure the deltas are returned to the buffer for the next flush.
    """
    pending = engine._pending
    if not any(pending.values()):
        return
    # Snapshot + reset synchronously (no await in between → no lost increments).
    snapshot = dict(pending)
    for key in pending:
        pending[key] = 0

    values = {}
    if snapshot["completed"]:
        values["pages_completed"] = CrawlJob.pages_completed + snapshot["completed"]
    if snapshot["failed"]:
        values["pages_failed"] = CrawlJob.pages_failed + snapshot["failed"]
    if snapshot["skipped"]:
        values["pages_skipped"] = CrawlJob.pages_skipped + snapshot["skipped"]
    if snapshot["chunks"]:
        values["chunks_created"] = CrawlJob.chunks_created + snapshot["chunks"]

    Maker = _maker()
    for attempt in range(5):
        try:
            async with service_session(Maker, reason="crawl_claim") as session:
                await session.execute(
                    update(CrawlJob)
                    .where(CrawlJob.id == engine.job_id)
                    .values(**values)
                )
                await session.commit()
            return
        except DBAPIError as e:
            if _is_deadlock(e) and attempt < 4:
                await asyncio.sleep(0.05 * (2**attempt))
                continue
            # Give the increments back so the next flush retries them, then bail
            # — counter telemetry must never abort the crawl.
            for key, val in snapshot.items():
                engine._pending[key] += val
            log.warning("counter_flush_failed job=%s err=%s", engine.job_id, e)
            return
        except Exception as e:  # noqa: BLE001 — telemetry must not kill the crawl
            for key, val in snapshot.items():
                engine._pending[key] += val
            log.warning("counter_flush_error job=%s err=%s", engine.job_id, e)
            return


def _next_crawl_at(frequency: str) -> Optional[datetime]:
    from datetime import timedelta

    now = datetime.now(timezone.utc)
    delta = {
        "hourly": timedelta(hours=1),
        "daily": timedelta(days=1),
        "weekly": timedelta(weeks=1),
        "monthly": timedelta(days=30),
    }.get(frequency)
    return (now + delta) if delta else None
