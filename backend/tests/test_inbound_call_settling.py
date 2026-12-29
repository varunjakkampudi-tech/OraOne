"""Inbound call settling: the admission reservation becomes actual usage.

Admission reserves the maximum call length; the call-end status callback
settles that reservation to the reported duration. Under-use frees cap
headroom, overage past the reservation counts in full, retried callbacks
never double-count or overwrite, and every invalid report fails closed
with the reservation still counting.

No call is placed. The database is a stateful fake answering the guardrail
and settling queries from in-memory rows, following
``test_inbound_call_metering.py``; the callback test signs for real.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.api.calls import routes as calls_routes
from app.database.session import get_db
from app.services.calls import guardrails, settling
from app.services.calls.settling import SettlementError

AUTH_TOKEN = "inbound-settling-auth-token"
BASE = "https://api.example.test"
STATUS = "/api/voice/status"
SID = "CA" + "7" * 32

PILOT_ENV = {
    "VOICE_CALLING_ENABLED": "true",
    "VOICE_CALLING_ORG_MINUTE_CAP": "100",
    "VOICE_CALLING_ORG_SPEND_CAP_INR": "1500",
    "VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR": "15",
}


def _set_env(monkeypatch, env):
    for name in (
        "VOICE_CALLING_ENABLED",
        "VOICE_CALLING_KILL_SWITCH",
        "VOICE_CALLING_ORG_MINUTE_CAP",
        "VOICE_CALLING_ORG_SPEND_CAP_INR",
        "VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR",
        "VOICE_CALLING_MAX_CALL_SECONDS",
        "VOICE_CALLING_CAP_WINDOW_DAYS",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)


class _FakeDb:
    """Stateful stand-in for the session guardrails and settling use."""

    def __init__(self, organization_id):
        self.organization_id = organization_id
        self.attempt_rows: list[tuple[str, int | None]] = []
        self.usage_rows: list[SimpleNamespace] = []
        self.commits = 0
        self.rollbacks = 0
        self.fail_scalar = False

    def _params(self, stmt) -> list:
        return list(stmt.compile().params.values())

    async def scalar(self, stmt):
        if self.fail_scalar:
            raise RuntimeError("metering store unavailable")
        text = str(stmt)
        if "inbound_call_usage" in text:
            sid = next((v for v in self._params(stmt) if isinstance(v, str)), None)
            for row in self.usage_rows:
                if row.twilio_call_sid == sid:
                    return row
            return None
        if "organizations" in text:
            return self.organization_id
        return None

    async def execute(self, stmt):
        text = str(stmt)
        if "inbound_call_usage" in text:
            since = next(
                (v for v in self._params(stmt) if isinstance(v, datetime)), None
            )
            # The guardrail query coalesces actual over reserved minutes.
            rows = [
                (
                    row.actual_minutes
                    if row.actual_minutes is not None
                    else row.reserved_minutes,
                )
                for row in self.usage_rows
                if row.organization_id == self.organization_id
                and (since is None or row.started_at >= since)
            ]
            return SimpleNamespace(all=lambda: rows)
        return SimpleNamespace(all=lambda: list(self.attempt_rows))

    def add(self, obj):
        self.usage_rows.append(obj)

    async def flush(self):
        return None

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


@pytest.fixture
def harness(monkeypatch):
    _set_env(monkeypatch, PILOT_ENV)
    org_id = uuid.uuid4()
    return SimpleNamespace(db=_FakeDb(org_id), org_id=org_id)


def _seed(harness, *, reserved=5, sid=SID, organization_id=None):
    row = SimpleNamespace(
        organization_id=organization_id or harness.org_id,
        twilio_call_sid=sid,
        reserved_minutes=reserved,
        actual_duration_seconds=None,
        actual_minutes=None,
        settled_cost_inr=None,
        cost_source=None,
        call_status=None,
        settled_at=None,
        started_at=datetime.now(timezone.utc),
    )
    harness.db.usage_rows.append(row)
    return row


def _settle(harness, **kwargs):
    kwargs.setdefault("call_sid", SID)
    return asyncio.run(settling.settle_inbound_call(harness.db, **kwargs))


def _used_minutes(harness) -> int:
    return asyncio.run(
        guardrails.org_used_minutes(
            harness.db,
            organization_id=harness.org_id,
            config=guardrails.load_guardrails(),
        )
    )


# ── settling under and over the reservation ──────────────────────────────────


def test_settle_under_reservation_frees_headroom(harness):
    row = _seed(harness, reserved=5)
    assert _used_minutes(harness) == 5

    result = _settle(harness, actual_duration_seconds=61)

    assert result.already_settled is False
    assert result.actual_minutes == 2  # 61s rounds up
    assert result.released_minutes == 3
    assert result.overage_minutes == 0
    # Priced at the configured estimated rate: 2 minutes at Rs 15.
    assert result.settled_cost_inr == Decimal("30.00")
    assert result.cost_source == "estimated_rate"
    assert row.actual_duration_seconds == 61
    assert row.call_status == "completed"
    assert row.settled_at is not None
    assert _used_minutes(harness) == 2


def test_settle_over_reservation_records_overage_in_full(harness):
    _seed(harness, reserved=5)

    result = _settle(harness, actual_duration_seconds=12 * 60)

    assert result.actual_minutes == 12
    assert result.overage_minutes == 7
    assert result.released_minutes == 0
    assert _used_minutes(harness) == 12


def test_overage_past_the_cap_blocks_the_next_call(harness):
    # 96 minutes already used elsewhere; this call reserved 5 but ran 12,
    # carrying the organization past the 100-minute cap. The overage is
    # counted, so the next reservation is refused.
    harness.db.attempt_rows = [("completed", 96 * 60)]
    _seed(harness, reserved=5)
    _settle(harness, actual_duration_seconds=12 * 60)

    assert _used_minutes(harness) == 108
    reason = asyncio.run(
        guardrails.check_org_caps(
            harness.db, organization_id=harness.org_id, reserve=True
        )
    )
    assert reason is not None and "minute cap" in reason


def test_settled_headroom_admits_a_call_the_reservation_blocked(harness):
    # 96 used elsewhere + this call's 5 reserved = 101 counted, so another
    # reservation is refused. Settling this call at 1 actual minute frees
    # the headroom again.
    harness.db.attempt_rows = [("completed", 96 * 60)]
    _seed(harness, reserved=5)
    blocked = asyncio.run(
        guardrails.check_org_caps(
            harness.db, organization_id=harness.org_id, reserve=True
        )
    )
    assert blocked is not None

    _settle(harness, actual_duration_seconds=45)

    assert _used_minutes(harness) == 97
    assert (
        asyncio.run(
            guardrails.check_org_caps(
                harness.db, organization_id=harness.org_id, reserve=False
            )
        )
        is None
    )


def test_provider_reported_cost_is_stored_as_reported(harness):
    row = _seed(harness)
    result = _settle(
        harness, actual_duration_seconds=61, actual_cost_inr=Decimal("41.50")
    )
    assert result.settled_cost_inr == Decimal("41.50")
    assert result.cost_source == "provider"
    assert row.settled_cost_inr == Decimal("41.50")


def test_no_configured_rate_settles_minutes_without_inventing_cost(
    harness, monkeypatch
):
    _set_env(monkeypatch, {})
    row = _seed(harness)
    result = _settle(harness, actual_duration_seconds=61)
    assert result.actual_minutes == 2
    assert result.settled_cost_inr is None
    assert result.cost_source is None
    assert row.settled_at is not None
    assert _used_minutes(harness) == 2


def test_settling_still_runs_when_calling_is_switched_off(harness, monkeypatch):
    _set_env(monkeypatch, {**PILOT_ENV, "VOICE_CALLING_KILL_SWITCH": "true"})
    _seed(harness)
    result = _settle(harness, actual_duration_seconds=30)
    assert result.actual_minutes == 1


def test_zero_duration_settles_to_zero_minutes(harness):
    _seed(harness)
    result = _settle(harness, actual_duration_seconds=0, call_status="no-answer")
    assert result.actual_minutes == 0
    assert result.released_minutes == 5
    assert _used_minutes(harness) == 0


# ── idempotency and conflicts ────────────────────────────────────────────────


def test_repeat_settle_with_same_values_is_idempotent(harness):
    row = _seed(harness)
    first = _settle(harness, actual_duration_seconds=61)
    settled_at = row.settled_at

    second = _settle(harness, actual_duration_seconds=61)

    assert second.already_settled is True
    assert second.actual_minutes == first.actual_minutes
    assert second.settled_cost_inr == first.settled_cost_inr
    assert row.settled_at == settled_at
    assert _used_minutes(harness) == 2  # counted once


def test_conflicting_repeat_is_refused_without_overwriting(harness):
    row = _seed(harness)
    _settle(harness, actual_duration_seconds=61)

    with pytest.raises(SettlementError) as exc:
        _settle(harness, actual_duration_seconds=300)
    assert exc.value.reason == "settlement_conflict"
    assert row.actual_duration_seconds == 61
    assert row.actual_minutes == 2
    assert _used_minutes(harness) == 2


def test_conflicting_status_repeat_is_refused(harness):
    _seed(harness)
    _settle(harness, actual_duration_seconds=61)
    with pytest.raises(SettlementError) as exc:
        _settle(harness, actual_duration_seconds=61, call_status="failed")
    assert exc.value.reason == "settlement_conflict"


def test_conflicting_provider_cost_repeat_is_refused(harness):
    _seed(harness)
    _settle(harness, actual_duration_seconds=61, actual_cost_inr=Decimal("10"))
    with pytest.raises(SettlementError) as exc:
        _settle(harness, actual_duration_seconds=61, actual_cost_inr=Decimal("11"))
    assert exc.value.reason == "settlement_conflict"
    # The identical provider cost repeats cleanly.
    again = _settle(
        harness, actual_duration_seconds=61, actual_cost_inr=Decimal("10.00")
    )
    assert again.already_settled is True


# ── fail closed: nothing written, reservation keeps counting ────────────────


def test_missing_usage_row_fails_closed(harness):
    with pytest.raises(SettlementError) as exc:
        _settle(harness, actual_duration_seconds=61)
    assert exc.value.reason == "usage_not_found"


def test_organization_mismatch_fails_closed(harness):
    row = _seed(harness, organization_id=uuid.uuid4())
    with pytest.raises(SettlementError) as exc:
        _settle(
            harness,
            actual_duration_seconds=61,
            organization_id=harness.org_id,
        )
    assert exc.value.reason == "organization_mismatch"
    assert row.settled_at is None


@pytest.mark.parametrize(
    "duration", [-1, -300, settling.MAX_SETTLE_DURATION_SECONDS + 1, 1.5, "61", True]
)
def test_invalid_duration_fails_closed(harness, duration):
    row = _seed(harness)
    with pytest.raises(SettlementError) as exc:
        _settle(harness, actual_duration_seconds=duration)
    assert exc.value.reason == "invalid_duration"
    assert row.settled_at is None
    assert _used_minutes(harness) == 5  # reservation still counts in full


@pytest.mark.parametrize(
    "status,reason",
    [
        ("in-progress", "call_not_ended"),
        ("ringing", "call_not_ended"),
        ("queued", "call_not_ended"),
        ("exploded", "unknown_status"),
        ("", "unknown_status"),
    ],
)
def test_non_final_or_unknown_status_fails_closed(harness, status, reason):
    row = _seed(harness)
    with pytest.raises(SettlementError) as exc:
        _settle(harness, actual_duration_seconds=61, call_status=status)
    assert exc.value.reason == reason
    assert row.settled_at is None
    assert _used_minutes(harness) == 5


@pytest.mark.parametrize("cost", [Decimal("-1"), Decimal("NaN"), "many", 1.5])
def test_invalid_cost_fails_closed(harness, cost):
    row = _seed(harness)
    with pytest.raises(SettlementError) as exc:
        _settle(harness, actual_duration_seconds=61, actual_cost_inr=cost)
    assert exc.value.reason == "invalid_cost"
    assert row.settled_at is None


@pytest.mark.parametrize("sid", ["", "   ", "x" * 65])
def test_invalid_call_sid_fails_closed(harness, sid):
    _seed(harness)
    with pytest.raises(SettlementError) as exc:
        _settle(harness, call_sid=sid, actual_duration_seconds=61)
    assert exc.value.reason == "invalid_call_sid"


# ── the signed call-end callback settles ─────────────────────────────────────


@pytest.fixture
def callback(harness, monkeypatch):
    cfg = SimpleNamespace(
        twilio_auth_token=AUTH_TOKEN,
        public_api_base_url=BASE,
    )
    monkeypatch.setattr(calls_routes, "get_channels_config", lambda: cfg)

    async def fake_stamp(session, *, reason):
        return None

    monkeypatch.setattr(calls_routes, "stamp_service_context", fake_stamp)
    app = FastAPI()
    app.include_router(calls_routes.callback_router)
    app.dependency_overrides[get_db] = lambda: harness.db
    harness.client = TestClient(app)
    return harness


def _post_status(state, form):
    signature = RequestValidator(AUTH_TOKEN).compute_signature(BASE + STATUS, form)
    return state.client.post(
        STATUS, data=form, headers={"x-twilio-signature": signature}
    )


def test_status_callback_settles_the_inbound_call(callback):
    row = _seed(callback, reserved=5)
    form = {
        "CallSid": SID,
        "CallStatus": "completed",
        "CallDuration": "61",
        "Direction": "inbound",
    }
    response = _post_status(callback, form)

    assert response.status_code == 204
    assert row.actual_duration_seconds == 61
    assert row.actual_minutes == 2
    assert row.settled_at is not None
    assert _used_minutes(callback) == 2

    # A retried callback settles nothing twice and still succeeds.
    assert _post_status(callback, form).status_code == 204
    assert row.actual_minutes == 2
    assert _used_minutes(callback) == 2


def test_status_callback_without_duration_leaves_reservation_counting(callback):
    row = _seed(callback, reserved=5)
    form = {"CallSid": SID, "CallStatus": "completed", "Direction": "inbound"}
    assert _post_status(callback, form).status_code == 204
    assert row.settled_at is None
    assert _used_minutes(callback) == 5


def test_settling_failure_never_fails_the_callback(callback):
    row = _seed(callback, reserved=5)
    callback.db.fail_scalar = True
    form = {
        "CallSid": SID,
        "CallStatus": "completed",
        "CallDuration": "61",
        "Direction": "inbound",
    }
    # The outbound recorder also reads through the session; make only the
    # settling read fail by failing after its lookup would have run.
    callback.db.fail_scalar = False
    real_scalar = callback.db.scalar
    calls = {"count": 0}

    async def flaky_scalar(stmt):
        calls["count"] += 1
        if calls["count"] > 1:
            raise RuntimeError("metering store unavailable")
        return await real_scalar(stmt)

    callback.db.scalar = flaky_scalar
    assert _post_status(callback, form).status_code == 204
    assert row.settled_at is None
    assert callback.db.rollbacks >= 1
