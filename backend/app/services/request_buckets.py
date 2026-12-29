"""Persisted hourly request buckets for error rate and latency.

``app.middleware.request_context`` calls :func:`note_request` for every
HTTP response. Counts accumulate in-process per UTC hour and flush to
``request_hourly_buckets`` in batches — when a worker has
``FLUSH_THRESHOLD`` unflushed requests or ``FLUSH_INTERVAL_SECONDS``
have passed since its last flush, whichever comes first — with one
atomic upsert per bucket, so concurrent workers add to the same row
instead of overwriting each other. The Super Admin console also flushes
the serving worker before reading, so the figure it shows is current
for that worker; other workers lag by at most one batch.

Everything on the write path is fail-open: a failed flush restores the
pending counts for the next attempt and never changes the response the
caller gets. Pending state is five integers per hour, so a database
outage cannot grow it without bound. A hard process kill can lose at
most one unflushed batch per worker; the console labels the scope
instead of implying exactness.

Each bucket also aggregates the middleware-measured response
durations (migration ``0097``): sample count, summed milliseconds
and the slowest single response, so latency alerting measures the
same platform-wide window as the error rate. Responses recorded
without a duration (and every row written before ``0097``) contribute
counts but no latency sample; readers report that as insufficient
latency data, never as a zero average.

Buckets are pruned after 90 days by the daily retention pass
(``app.services.ops_service.prune_retention``); readers use at most the
trailing 7 days.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.operations import RequestHourlyBucket

log = logging.getLogger("app.request_buckets")

#: Flush a worker's pending counts at this many unflushed requests…
FLUSH_THRESHOLD = 50
#: …or this many seconds after its last flush, whichever comes first.
FLUSH_INTERVAL_SECONDS = 10.0

#: bucket_start -> [total_requests, server_errors, latency_samples,
#: latency_total_ms, latency_max_ms] not yet persisted.
_pending: dict[datetime, list[int]] = {}
_pending_total = 0
_last_flush_monotonic: Optional[float] = None


def bucket_start_for(moment: datetime) -> datetime:
    """Start of the UTC hour containing ``moment`` (naive = UTC)."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def pending_counts() -> dict[datetime, tuple[int, int, int, int, int]]:
    """Snapshot of unflushed aggregates, for tests and diagnostics.

    Each value is ``(total_requests, server_errors, latency_samples,
    latency_total_ms, latency_max_ms)`` for that bucket.
    """
    return {
        bucket: (counts[0], counts[1], counts[2], counts[3], counts[4])
        for bucket, counts in _pending.items()
    }


def reset_pending() -> None:
    """Drop pending counts and flush timing (tests only)."""
    global _pending_total, _last_flush_monotonic
    _pending.clear()
    _pending_total = 0
    _last_flush_monotonic = None


def _record(
    status_code: int, moment: datetime, duration_ms: Optional[int] = None
) -> None:
    global _pending_total
    bucket = bucket_start_for(moment)
    counts = _pending.setdefault(bucket, [0, 0, 0, 0, 0])
    counts[0] += 1
    if status_code >= 500:
        counts[1] += 1
    if duration_ms is not None and duration_ms >= 0:
        counts[2] += 1
        counts[3] += duration_ms
        counts[4] = max(counts[4], duration_ms)
    _pending_total += 1


def _flush_due(now_monotonic: float) -> bool:
    if _pending_total == 0:
        return False
    if _pending_total >= FLUSH_THRESHOLD:
        return True
    if _last_flush_monotonic is None:
        # First counts after process start: start the interval clock so
        # a quiet worker still flushes within FLUSH_INTERVAL_SECONDS of
        # its next request instead of holding counts indefinitely.
        return False
    return now_monotonic - _last_flush_monotonic >= FLUSH_INTERVAL_SECONDS


async def note_request(
    status_code: int,
    *,
    duration_ms: Optional[int] = None,
    now: Optional[datetime] = None,
    monotonic: Optional[float] = None,
) -> None:
    """Count one HTTP response; flush when a batch is due. Never raises.

    ``duration_ms`` is the middleware-measured response duration;
    omit it (or pass a negative value) to record counts only, with no
    latency sample for this response.
    """
    global _last_flush_monotonic
    try:
        moment = now or datetime.now(timezone.utc)
        tick = time.monotonic() if monotonic is None else monotonic
        if _last_flush_monotonic is None:
            _last_flush_monotonic = tick
        _record(status_code, moment, duration_ms)
        if _flush_due(tick):
            await flush_pending(monotonic=tick)
    except Exception:  # noqa: BLE001 — counting must never fail a request
        log.warning("request_bucket.note_failed", exc_info=False)


def upsert_statement(
    bucket: datetime,
    total: int,
    server_errors: int,
    latency_samples: int = 0,
    latency_total_ms: int = 0,
    latency_max_ms: int = 0,
):
    """Atomic add-to-bucket upsert; concurrent workers never overwrite.

    Counts and latency sums add; the slowest-response figure keeps
    the greater of the stored and incoming maxima.
    """
    stmt = pg_insert(RequestHourlyBucket).values(
        id=uuid.uuid4(),
        bucket_start=bucket,
        total_requests=total,
        server_errors=server_errors,
        latency_sample_count=latency_samples,
        latency_total_ms=latency_total_ms,
        latency_max_ms=latency_max_ms,
        # Core insert: the ORM timestamp defaults do not apply, and the
        # columns are NOT NULL, so stamp them explicitly.
        created_at=func.now(),
        updated_at=func.now(),
    )
    return stmt.on_conflict_do_update(
        index_elements=["bucket_start"],
        set_={
            "total_requests": RequestHourlyBucket.total_requests
            + stmt.excluded.total_requests,
            "server_errors": RequestHourlyBucket.server_errors
            + stmt.excluded.server_errors,
            "latency_sample_count": RequestHourlyBucket.latency_sample_count
            + stmt.excluded.latency_sample_count,
            "latency_total_ms": RequestHourlyBucket.latency_total_ms
            + stmt.excluded.latency_total_ms,
            "latency_max_ms": func.greatest(
                RequestHourlyBucket.latency_max_ms,
                stmt.excluded.latency_max_ms,
            ),
            "updated_at": func.now(),
        },
    )


async def flush_pending(
    *,
    session_factory: Any = None,
    monotonic: Optional[float] = None,
) -> bool:
    """Persist pending counts in one transaction. Fail-open.

    Returns True when nothing is left pending. On failure the counts
    are restored so the next flush retries them; the caller (request
    path or console read) is never failed by bucket recording.
    """
    global _pending_total, _last_flush_monotonic
    if _pending_total == 0:
        return True
    batch = {bucket: list(counts) for bucket, counts in _pending.items()}
    batch_total = _pending_total
    _pending.clear()
    _pending_total = 0
    try:
        factory = session_factory
        if factory is None:
            from app.database import session as db_session

            factory = db_session.AsyncSessionLocal
        if factory is None:
            raise RuntimeError("database session factory unavailable")
        async with factory() as session:
            # request_hourly_buckets is service-only under RLS; the
            # stamp failure lands in the fail-open handler below.
            from app.database.rls import stamp_service_context

            await stamp_service_context(session, reason="request_bucket_flush")
            for bucket in sorted(batch):
                total, server_errors, samples, total_ms, max_ms = batch[bucket]
                await session.execute(
                    upsert_statement(
                        bucket, total, server_errors, samples, total_ms, max_ms
                    )
                )
            await session.commit()
    except Exception as exc:  # noqa: BLE001 — recording must never fail a request
        for bucket, values in batch.items():
            counts = _pending.setdefault(bucket, [0, 0, 0, 0, 0])
            counts[0] += values[0]
            counts[1] += values[1]
            counts[2] += values[2]
            counts[3] += values[3]
            counts[4] = max(counts[4], values[4])
        _pending_total += batch_total
        log.warning("request_bucket.flush_failed error_type=%s", type(exc).__name__)
        return False
    _last_flush_monotonic = time.monotonic() if monotonic is None else monotonic
    return True


def window_start(now: datetime, hours: int) -> datetime:
    """First bucket of a trailing window of ``hours`` hourly buckets.

    The window is the current (partial) UTC hour plus the previous
    ``hours - 1`` buckets, so a "last 24 hours" figure covers the
    trailing 24 hourly buckets exactly — labelled as such, never as a
    rolling 24.0-hour span the buckets cannot prove.
    """
    return bucket_start_for(now) - timedelta(hours=hours - 1)


async def persisted_totals(
    session: AsyncSession, *, now: datetime, hours: int
) -> Optional[dict[str, Any]]:
    """Summed buckets for a trailing window, or ``None`` if unreadable.

    ``None`` (query failed, e.g. migration not applied yet) is distinct
    from an empty window: callers fall back to per-worker counters and
    say so, instead of reporting a fabricated zero. The session is
    rolled back on failure so later console queries still run.
    """
    start = window_start(now, hours)
    current = bucket_start_for(now)
    try:
        row = (
            await session.execute(
                select(
                    func.coalesce(func.sum(RequestHourlyBucket.total_requests), 0),
                    func.coalesce(func.sum(RequestHourlyBucket.server_errors), 0),
                    func.count(RequestHourlyBucket.id),
                    func.max(RequestHourlyBucket.bucket_start),
                    func.coalesce(
                        func.sum(RequestHourlyBucket.latency_sample_count), 0
                    ),
                    func.coalesce(func.sum(RequestHourlyBucket.latency_total_ms), 0),
                    func.coalesce(func.max(RequestHourlyBucket.latency_max_ms), 0),
                ).where(
                    RequestHourlyBucket.bucket_start >= start,
                    RequestHourlyBucket.bucket_start <= current,
                )
            )
        ).one()
    except Exception as exc:  # noqa: BLE001 — console must not 500 on this
        log.warning("request_bucket.read_failed error_type=%s", type(exc).__name__)
        try:
            await session.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None
    latest = row[3]
    latency_samples = int(row[4] or 0)
    latency_total_ms = int(row[5] or 0)
    return {
        "window_hours": hours,
        "window_start": start.isoformat(),
        "total_requests": int(row[0] or 0),
        "server_errors": int(row[1] or 0),
        "bucket_count": int(row[2] or 0),
        "latest_bucket_start": latest.isoformat() if latest else None,
        "latency_sample_count": latency_samples,
        "latency_total_ms": latency_total_ms,
        "latency_max_ms": int(row[6] or 0),
        # Mean measured duration, or None when no response in the
        # window carried a duration sample (pre-0097 rows, or no
        # traffic): insufficient data, never a fabricated 0ms.
        "avg_latency_ms": (
            round(latency_total_ms / latency_samples, 1)
            if latency_samples > 0
            else None
        ),
    }
