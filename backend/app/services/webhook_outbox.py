"""Transactional outbox drain worker for webhooks.

Pattern:
    business transaction
        -> INSERT business rows
        -> INSERT webhook_outbox row(s)   (same session, same commit)
        -> COMMIT once
                |
                v
        this worker polls `webhook_outbox` for `pending` rows and hands
        them to the existing delivery machinery in app.services.webhook_service

This closes the gap a naive `asyncio.create_task(deliver(...))` has: if the
process crashes between committing business data and firing the webhook,
a fire-and-forget task is lost forever with no record it ever should have
happened. An outbox row, by contrast, only exists if the surrounding
transaction actually committed — so it WILL be delivered (eventually, by
this poller), even across a restart.

Single-process, best-effort poller — matches the same trade-off already
accepted by app/services/workflow_scheduler.py for this self-hosted scale.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.webhook import OutboxStatus, WebhookOutbox
from app.database.session import AsyncSessionLocal, init_engine
from app.database.rls import service_session, stamp_org_context

log = logging.getLogger("app.webhooks.outbox")

_POLL_SECONDS = 5
_BATCH_SIZE = 20
_MAX_ATTEMPTS = 5
# Failed deliveries wait 5s, 10s, 20s ... up to 15 minutes, so a short outage at
# the customer's endpoint does not use up every attempt in half a minute.
_BACKOFF_BASE_SECONDS = 5
_BACKOFF_CAP_SECONDS = 15 * 60


def _retry_at(attempts: int) -> datetime:
    delay = min(
        _BACKOFF_CAP_SECONDS, _BACKOFF_BASE_SECONDS * (2 ** max(0, attempts - 1))
    )
    return _utcnow() + timedelta(seconds=delay)


_STALE_PROCESSING_SECONDS = (
    120  # reclaim rows stuck in PROCESSING (worker crashed mid-delivery)
)

_task: Optional[asyncio.Task] = None
# Rows currently being delivered by this process. The claim commit releases
# the row lock before network I/O, so without this guard two overlapping
# _deliver_outbox_row calls for the same row would both see PROCESSING and
# both send. Cross-process duplicates remain bounded by the claim/stale
# sweep plus the stable evt_outbox_<id> idempotency key (at-least-once).
_inflight: set[uuid.UUID] = set()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def enqueue(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    event: str,
    data: dict[str, Any],
) -> WebhookOutbox:
    """Add a pending outbox row to ``session`` — caller commits alongside
    their own business-data changes so both succeed or fail together."""
    row = WebhookOutbox(organization_id=organization_id, event=event, payload=data)
    session.add(row)
    return row


def _maker():
    if AsyncSessionLocal is None:
        init_engine()
    from app.database.session import AsyncSessionLocal as Maker

    return Maker


def _log_loop_death(task: asyncio.Task) -> None:
    if task.cancelled():
        return
    failure = task.exception()
    if failure is not None:
        # Exception type only: text can carry tenant/provider details.
        log.error("webhook outbox loop died (%s)", type(failure).__name__)


def start_outbox_worker() -> Optional[asyncio.Task]:
    """Launch the drain loop once (idempotent).

    Returns the loop task so the owning process can watch it: if the loop
    dies, the owner must restart rather than keep running half-working
    (``backend/worker.py`` does exactly that). Returns ``None`` when no
    event loop is running and nothing was started.
    """
    global _task
    if _task is not None and not _task.done():
        return _task
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        log.warning("no running event loop; webhook outbox worker not started")
        return None
    _task = loop.create_task(_loop(), name="webhook-outbox")
    # Death must never be silent, including when the loop runs inside an API
    # process (RUN_BACKGROUND_WORKERS) where no worker watcher restarts it.
    # The dedicated worker additionally watches this task and exits.
    _task.add_done_callback(_log_loop_death)
    log.info("webhook outbox worker started")
    return _task


async def stop_outbox_worker() -> None:
    """Cancel the drain loop and wait for it to unwind — called on app
    shutdown so a restart doesn't leave a dangling task on the old event loop
    or race the DB engine being disposed mid-tick."""
    global _task
    if _task is None or _task.done():
        return
    _task.cancel()
    try:
        await _task
    except asyncio.CancelledError:
        pass
    _task = None
    log.info("webhook outbox worker stopped")


async def _loop() -> None:
    await asyncio.sleep(5)  # let app startup finish first
    while True:
        try:
            await _tick()
        except Exception as exc:  # pragma: no cover - resilience
            log.warning("outbox tick failed: %s", exc)
        await asyncio.sleep(_POLL_SECONDS)


async def _tick() -> None:

    Maker = _maker()
    async with service_session(Maker, reason="webhook_outbox_claim") as session:
        # Reclaim rows stuck in PROCESSING past the stale threshold — this is
        # what happens if the worker process crashes/is killed between
        # claiming a batch and finishing delivery. Without this, such rows
        # would be stuck forever since nothing else ever revisits PROCESSING.
        stale_cutoff = _utcnow() - timedelta(seconds=_STALE_PROCESSING_SECONDS)
        stale_rows = list(
            (
                await session.scalars(
                    select(WebhookOutbox)
                    .where(
                        WebhookOutbox.status == OutboxStatus.PROCESSING,
                        WebhookOutbox.updated_at < stale_cutoff,
                    )
                    # Two pollers must not both reclaim (and double-count an
                    # attempt on) the same stale row.
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )
        for row in stale_rows:
            log.warning(
                "reclaiming stale PROCESSING outbox row id=%s (worker likely crashed mid-delivery)",
                row.id,
            )
            # A reclaim counts as an attempt. A payload that crashes the worker every
            # time must reach FAILED instead of looping forever.
            row.attempts = (row.attempts or 0) + 1
            row.last_error = "reclaimed after worker interruption"[:500]
            if row.attempts >= _MAX_ATTEMPTS:
                row.status = OutboxStatus.FAILED
                row.processed_at = _utcnow()
                row.next_attempt_at = None
            else:
                row.status = OutboxStatus.PENDING
                row.next_attempt_at = _retry_at(row.attempts)
        if stale_rows:
            await session.commit()

        rows = list(
            (
                await session.scalars(
                    select(WebhookOutbox)
                    .where(WebhookOutbox.status == OutboxStatus.PENDING)
                    .where(
                        or_(
                            WebhookOutbox.next_attempt_at.is_(None),
                            WebhookOutbox.next_attempt_at <= _utcnow(),
                        )
                    )
                    .order_by(WebhookOutbox.created_at)
                    .with_for_update(skip_locked=True)
                    .limit(_BATCH_SIZE)
                )
            ).all()
        )
        if not rows:
            return
        # Claim them (PROCESSING) in one commit so a second poller replica
        # (if ever run) wouldn't double-process the same batch.
        for row in rows:
            row.status = OutboxStatus.PROCESSING
        await session.commit()

    for row in rows:
        await _deliver_outbox_row(row.id)


async def _deliver_outbox_row(outbox_id: uuid.UUID) -> None:
    if outbox_id in _inflight:
        log.warning("outbox row id=%s already in flight; skipping duplicate", outbox_id)
        return
    _inflight.add(outbox_id)
    try:
        await _deliver_outbox_row_once(outbox_id)
    finally:
        _inflight.discard(outbox_id)


async def _deliver_outbox_row_once(outbox_id: uuid.UUID) -> None:
    from app.services import webhook_service

    Maker = _maker()
    async with service_session(Maker, reason="webhook_outbox_delivery") as session:
        row = await session.scalar(
            select(WebhookOutbox)
            .where(WebhookOutbox.id == outbox_id)
            .with_for_update(skip_locked=True)
        )
        if row is None or row.status in {OutboxStatus.COMPLETED, OutboxStatus.FAILED}:
            return
        # Direct callers/tests may deliver a pending row; claim it under the
        # same row lock used by the polling batch before releasing the lock.
        row.status = OutboxStatus.PROCESSING
        await session.commit()
        # Claim ran in service context; delivery is one tenant's work.
        await stamp_org_context(session, organization_id=row.organization_id)
        try:
            result = await webhook_service.deliver_event(
                session,
                row.organization_id,
                row.event,
                row.payload.get("data", row.payload),
                event_id=f"evt_outbox_{row.id}",
                isolated_delivery=True,
            )
            row.attempts = (row.attempts or 0) + 1
            if result.failed:
                row.last_error = f"{result.failed} webhook endpoint(s) failed"
                row.status = (
                    OutboxStatus.FAILED
                    if row.attempts >= _MAX_ATTEMPTS
                    else OutboxStatus.PENDING
                )
                if row.status == OutboxStatus.FAILED:
                    row.processed_at = _utcnow()
                    row.next_attempt_at = None
                else:
                    row.next_attempt_at = _retry_at(row.attempts)
                log.warning(
                    "outbox delivery incomplete id=%s event=%s succeeded=%d failed=%d attempt=%d",
                    row.id,
                    row.event,
                    result.succeeded,
                    result.failed,
                    row.attempts,
                )
            else:
                row.status = OutboxStatus.COMPLETED
                row.processed_at = _utcnow()
                row.next_attempt_at = None
                row.last_error = None
                log.info(
                    "outbox delivered id=%s event=%s succeeded=%d",
                    row.id,
                    row.event,
                    result.succeeded,
                )
        except Exception as e:  # noqa: BLE001
            row.attempts = (row.attempts or 0) + 1
            row.last_error = str(e)[:500]
            row.status = (
                OutboxStatus.FAILED
                if row.attempts >= _MAX_ATTEMPTS
                else OutboxStatus.PENDING
            )
            if row.status == OutboxStatus.PENDING:
                row.next_attempt_at = _retry_at(row.attempts)
            else:
                # Dead-letter must be terminal-stamped like the result.failed
                # path; it previously left processed_at/next_attempt_at stale.
                row.processed_at = _utcnow()
                row.next_attempt_at = None
            log.warning(
                "outbox delivery failed id=%s event=%s attempt=%d err=%s",
                row.id,
                row.event,
                row.attempts,
                e,
            )
        await session.commit()
