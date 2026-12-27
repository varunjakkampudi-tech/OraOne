"""Webhook outbox drills that run without Postgres.

test_webhook_outbox.py proves the transactional semantics against a real
database but skips entirely when Postgres is unreachable, so CI without a
database proved none of the restart / dead-letter / backoff behaviour.
These drills drive the real worker code (``_tick`` / ``_deliver_outbox_row``)
against an in-memory store: the fake session interprets the bind parameters
of the actual SQLAlchemy statements the worker builds (status + cutoff), so
the worker's own branching — due-only pickup, stale reclaim, backoff,
dead-letter, no-redelivery — is what is under test. Row-lock/skip-locked
semantics still belong to the Postgres tests.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.database.models.webhook import OutboxStatus, WebhookOutbox
from app.services import webhook_outbox, webhook_service
from app.services.egress_guard import PinnedTarget
from app.services.webhook_service import DeliveryResult


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _row(store: dict, **overrides) -> WebhookOutbox:
    row = WebhookOutbox(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        event="agent.created",
        payload={"x": 1},
        status=OutboxStatus.PENDING,
        attempts=0,
        last_error=None,
        processed_at=None,
        next_attempt_at=None,
        created_at=_now(),
        updated_at=_now(),
    )
    for key, value in overrides.items():
        setattr(row, key, value)
    store[row.id] = row
    return row


class _Scalars:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)


class _FakeSession:
    """Minimal stand-in honouring the worker's two list queries + id lookup."""

    def __init__(self, store: dict):
        self._store = store

    async def scalars(self, stmt):
        params = list(stmt.compile().params.values())
        rows = list(self._store.values())
        if OutboxStatus.PROCESSING in params:  # stale-reclaim sweep
            cutoff = next(p for p in params if isinstance(p, datetime))
            return _Scalars(
                r
                for r in rows
                if r.status == OutboxStatus.PROCESSING and r.updated_at < cutoff
            )
        if OutboxStatus.PENDING in params:  # due-pending claim
            now = next(p for p in params if isinstance(p, datetime))
            due = [
                r
                for r in rows
                if r.status == OutboxStatus.PENDING
                and (r.next_attempt_at is None or r.next_attempt_at <= now)
            ]
            return _Scalars(sorted(due, key=lambda r: r.created_at))
        raise AssertionError(f"unexpected scalars query params: {params!r}")

    async def scalar(self, stmt):
        params = list(stmt.compile().params.values())
        row_id = next(p for p in params if isinstance(p, uuid.UUID))
        return self._store.get(row_id)

    async def commit(self):
        pass


@pytest.fixture
def store(monkeypatch):
    rows: dict = {}

    @asynccontextmanager
    async def fake_service_session(maker, *, reason):
        yield _FakeSession(rows)

    async def fake_stamp(session, *, organization_id):
        pass

    monkeypatch.setattr(webhook_outbox, "_maker", lambda: object())
    monkeypatch.setattr(webhook_outbox, "service_session", fake_service_session)
    monkeypatch.setattr(webhook_outbox, "stamp_org_context", fake_stamp)
    return rows


def _stub_deliver(monkeypatch, calls: list, result=None, exc=None, gate=None):
    async def fake_deliver_event(
        session, organization_id, event, data, *, event_id=None, isolated_delivery=False
    ):
        calls.append({"event": event, "data": data, "event_id": event_id})
        if gate is not None:
            await gate.wait()
        if exc is not None:
            raise exc
        return result or DeliveryResult(attempted=1, succeeded=1)

    monkeypatch.setattr(webhook_service, "deliver_event", fake_deliver_event)


# ── (1) restart recovery ────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_restart_tick_picks_up_due_pending_only(store, monkeypatch):
    """A restarted worker's first tick resumes due pending rows (with the
    stable evt_outbox_<id> idempotency key) and leaves not-yet-due and
    terminal rows alone."""
    due = _row(store, next_attempt_at=_now() - timedelta(seconds=1))
    future = _row(store, next_attempt_at=_now() + timedelta(minutes=5))
    done = _row(store, status=OutboxStatus.COMPLETED, attempts=1)
    calls: list = []
    _stub_deliver(monkeypatch, calls)

    await webhook_outbox._tick()  # first tick after restart

    assert [c["event_id"] for c in calls] == [f"evt_outbox_{due.id}"]
    assert due.status == OutboxStatus.COMPLETED and due.attempts == 1
    assert future.status == OutboxStatus.PENDING and future.attempts == 0
    assert done.status == OutboxStatus.COMPLETED and done.attempts == 1


@pytest.mark.asyncio
async def test_restart_reclaims_stale_processing_then_delivers_once(store, monkeypatch):
    """Crash mid-delivery: row stuck PROCESSING past the stale threshold is
    reclaimed (counts as an attempt, waits out backoff), then delivered
    exactly once when due."""
    row = _row(
        store,
        status=OutboxStatus.PROCESSING,
        updated_at=_now()
        - timedelta(seconds=webhook_outbox._STALE_PROCESSING_SECONDS + 30),
    )
    calls: list = []
    _stub_deliver(monkeypatch, calls)

    await webhook_outbox._tick()
    assert row.status == OutboxStatus.PENDING
    assert row.attempts == 1
    assert row.next_attempt_at is not None and row.next_attempt_at > _now()
    assert calls == []

    row.next_attempt_at = _now() - timedelta(seconds=1)  # backoff elapsed
    await webhook_outbox._tick()
    await webhook_outbox._tick()  # rerun must not redeliver
    assert len(calls) == 1
    assert row.status == OutboxStatus.COMPLETED


# ── (2) dead-letter ─────────────────────────────────────────────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["endpoint_failure", "exception"])
async def test_exhausted_retries_go_dead_letter_and_stop(store, monkeypatch, mode):
    row = _row(
        store,
        attempts=webhook_outbox._MAX_ATTEMPTS - 1,
        next_attempt_at=_now() - timedelta(seconds=1),
    )
    calls: list = []
    if mode == "exception":
        _stub_deliver(monkeypatch, calls, exc=RuntimeError("boom"))
    else:
        _stub_deliver(monkeypatch, calls, result=DeliveryResult(attempted=1, failed=1))

    await webhook_outbox._deliver_outbox_row(row.id)

    assert row.status == OutboxStatus.FAILED
    assert row.attempts == webhook_outbox._MAX_ATTEMPTS
    assert row.processed_at is not None  # terminal stamp, both failure paths
    assert row.next_attempt_at is None
    assert row.last_error

    # Dead-letter is terminal: neither a rerun nor a tick retries it.
    await webhook_outbox._deliver_outbox_row(row.id)
    await webhook_outbox._tick()
    assert len(calls) == 1
    assert row.attempts == webhook_outbox._MAX_ATTEMPTS


@pytest.mark.asyncio
async def test_stale_reclaim_at_max_attempts_dead_letters_without_sending(
    store, monkeypatch
):
    """A payload that crashes the worker every time must dead-letter via the
    reclaim path instead of looping forever."""
    row = _row(
        store,
        status=OutboxStatus.PROCESSING,
        attempts=webhook_outbox._MAX_ATTEMPTS - 1,
        updated_at=_now()
        - timedelta(seconds=webhook_outbox._STALE_PROCESSING_SECONDS + 30),
    )
    calls: list = []
    _stub_deliver(monkeypatch, calls)

    await webhook_outbox._tick()

    assert row.status == OutboxStatus.FAILED
    assert row.processed_at is not None and row.next_attempt_at is None
    assert calls == []


# ── (3) success marks sent once ─────────────────────────────────────────────
@pytest.mark.asyncio
async def test_success_marks_sent_once_no_redelivery_on_rerun(store, monkeypatch):
    row = _row(store, last_error="earlier failure", next_attempt_at=_now())
    calls: list = []
    _stub_deliver(monkeypatch, calls)

    await webhook_outbox._deliver_outbox_row(row.id)
    await webhook_outbox._deliver_outbox_row(row.id)  # rerun
    await webhook_outbox._tick()  # and a poller tick

    assert len(calls) == 1
    assert row.status == OutboxStatus.COMPLETED
    assert row.attempts == 1
    assert row.processed_at is not None
    assert row.next_attempt_at is None and row.last_error is None


@pytest.mark.asyncio
async def test_concurrent_delivery_of_same_row_sends_once(store, monkeypatch):
    """The claim commit releases the row lock before network I/O; overlapping
    deliveries of the same row in this process must not double-send."""
    row = _row(store)
    calls: list = []
    gate = asyncio.Event()
    _stub_deliver(monkeypatch, calls, gate=gate)

    first = asyncio.create_task(webhook_outbox._deliver_outbox_row(row.id))
    await asyncio.sleep(0.05)  # first delivery is in flight, holding the gate
    await webhook_outbox._deliver_outbox_row(row.id)  # duplicate: skipped
    gate.set()
    await first

    assert len(calls) == 1
    assert row.status == OutboxStatus.COMPLETED and row.attempts == 1


# ── (4) failure schedules backoff ───────────────────────────────────────────
@pytest.mark.asyncio
async def test_failure_schedules_backoff_and_tick_waits(store, monkeypatch):
    row = _row(store)
    calls: list = []
    _stub_deliver(monkeypatch, calls, result=DeliveryResult(attempted=1, failed=1))

    before = _now()
    await webhook_outbox._deliver_outbox_row(row.id)
    after = _now()

    assert row.status == OutboxStatus.PENDING and row.attempts == 1
    assert row.next_attempt_at is not None
    delay = webhook_outbox._BACKOFF_BASE_SECONDS
    assert before + timedelta(seconds=delay) <= row.next_attempt_at
    assert row.next_attempt_at <= after + timedelta(seconds=delay)

    await webhook_outbox._tick()  # not due yet: no immediate retry storm
    assert len(calls) == 1


def test_retry_backoff_grows_and_caps():
    delays = []
    for attempts in range(1, 12):
        before = _now()
        retry_at = webhook_outbox._retry_at(attempts)
        delays.append((retry_at - before).total_seconds())
    assert delays[:4] == pytest.approx([5, 10, 20, 40], abs=1)
    # Monotonic up to clock epsilon between the before/after reads.
    assert all(b >= a - 1 for a, b in zip(delays, delays[1:]))
    assert max(delays) <= webhook_outbox._BACKOFF_CAP_SECONDS + 1


# ── signature / timeout / non-2xx on the wire ───────────────────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [200, 204, 301, 404, 500])
async def test_deliver_once_signature_timeout_and_status(monkeypatch, status_code):
    captured: dict = {}

    class FakeClient:
        def __init__(self, **kwargs):
            captured["options"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, *, headers, extensions, content):
            captured["headers"] = headers
            captured["content"] = content
            return SimpleNamespace(status_code=status_code)

        def stream(self, method, url, **kwargs):
            captured["headers"] = kwargs["headers"]
            captured["content"] = kwargs["content"]

            class _Resp:
                headers = {}
                encoding = "utf-8"

                def __init__(self, status_code):
                    self.status_code = status_code

                async def aiter_bytes(self):
                    yield b""

            class _Stream:
                def __init__(self, resp):
                    self._resp = resp

                async def __aenter__(self):
                    return self._resp

                async def __aexit__(self, *args):
                    return False

            return _Stream(_Resp(status_code))

    monkeypatch.setattr(webhook_service.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(
        webhook_service,
        "resolve_public_target",
        lambda url, **_: PinnedTarget(url=url),
    )
    endpoint = SimpleNamespace(url="https://public.example/hook", secret="whsec_test")
    body = b'{"id":"evt_outbox_1"}'

    success, code, error = await webhook_service._deliver_once(
        endpoint, body, "agent.created", delivery_id="evt_outbox_1"
    )

    assert captured["options"]["timeout"] == webhook_service._TIMEOUT
    assert captured["options"]["follow_redirects"] is False
    assert captured["headers"]["X-OraOne-Delivery"] == "evt_outbox_1"
    ts, _, sig = captured["headers"]["X-OraOne-Signature"].partition(",v1=")
    expected = hmac.new(
        b"whsec_test", ts.removeprefix("t=").encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    assert sig == expected
    if 200 <= status_code < 300:
        assert success is True and error is None
    else:
        assert success is False and code == status_code
        assert error == f"HTTP {status_code}"


@pytest.mark.asyncio
async def test_deliver_once_timeout_is_a_failure_not_an_exception(monkeypatch):
    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            raise httpx.ReadTimeout("timed out")

        def stream(self, method, url, **kwargs):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(webhook_service.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(
        webhook_service,
        "resolve_public_target",
        lambda url, **_: PinnedTarget(url=url),
    )
    endpoint = SimpleNamespace(url="https://public.example/hook", secret="whsec_test")

    success, code, error = await webhook_service._deliver_once(
        endpoint, b"{}", "agent.created", delivery_id="evt-1"
    )
    assert success is False and code is None and "timed out" in error
