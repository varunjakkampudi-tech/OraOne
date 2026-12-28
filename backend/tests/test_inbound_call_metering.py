"""Inbound call metering: answered inbound calls count against the hard caps.

Admission reserves the maximum call length in a durable record keyed by the
provider call id, so inbound minutes bind against the same minute and spend
caps and kill switch as outbound calls, webhook retries never double-count,
and any metering failure refuses the call instead of answering it uncounted.

No call is placed. Webhooks are signed for real; the database is a stateful
fake that answers the guardrail queries from in-memory rows.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.api.voice import routes as voice_routes
from app.database.session import get_db
from app.services import omnichannel_service
from app.services.calls import guardrails
from app.services.voice import twiml

AUTH_TOKEN = "inbound-metering-auth-token"
BASE = "https://api.example.test"
BUSINESS = "+15550001111"
CALLER = "+447700900123"
INBOUND = "/api/voice/inbound"
GATHER = "/api/voice/gather"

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
    """Stateful stand-in for the session the voice routes and guardrails use."""

    def __init__(self, organization_id):
        self.organization_id = organization_id
        self.attempt_rows: list[tuple[str, int | None]] = []
        self.usage_rows: list[SimpleNamespace] = []
        self._pending: list[SimpleNamespace] = []
        self.commits = 0
        self.rollbacks = 0
        self.fail_commit = False
        self.fail_execute = False

    def _params(self, stmt) -> list:
        return list(stmt.compile().params.values())

    async def scalar(self, stmt):
        text = str(stmt)
        if "inbound_call_usage" in text:
            sid = next((v for v in self._params(stmt) if isinstance(v, str)), None)
            for row in [*self.usage_rows, *self._pending]:
                if row.twilio_call_sid == sid:
                    return row
            return None
        if "organizations" in text:
            return self.organization_id
        return None

    async def execute(self, stmt):
        if self.fail_execute:
            raise RuntimeError("metering store unavailable")
        text = str(stmt)
        if "inbound_call_usage" in text:
            since = next(
                (v for v in self._params(stmt) if isinstance(v, datetime)), None
            )
            rows = [
                (row.reserved_minutes,)
                for row in [*self.usage_rows, *self._pending]
                if row.organization_id == self.organization_id
                and (since is None or row.started_at >= since)
            ]
            return SimpleNamespace(all=lambda: rows)
        return SimpleNamespace(all=lambda: list(self.attempt_rows))

    def add(self, obj):
        self._pending.append(obj)

    async def flush(self):
        return None

    async def commit(self):
        if self.fail_commit:
            raise RuntimeError("metering commit failed")
        self.usage_rows.extend(self._pending)
        self._pending.clear()
        self.commits += 1

    async def rollback(self):
        self._pending.clear()
        self.rollbacks += 1


@pytest.fixture
def harness(monkeypatch):
    _set_env(monkeypatch, PILOT_ENV)
    org_id = uuid.uuid4()
    db = _FakeDb(org_id)
    state = SimpleNamespace(db=db, org_id=org_id, handled=[])
    cfg = SimpleNamespace(
        twilio_auth_token=AUTH_TOKEN,
        public_api_base_url=BASE,
        voice_say_voice="alice",
        voice_handoff_number="",
        elevenlabs_api_key="",
        elevenlabs_voice_id="",
    )
    monkeypatch.setattr(voice_routes, "get_channels_config", lambda: cfg)

    async def resolve(_db, _business_number):
        return SimpleNamespace(
            organization_id=org_id, agent_id=uuid.uuid4(), project_id=None
        )

    monkeypatch.setattr(voice_routes, "_resolve_binding", resolve)

    async def handle(_db, msg):
        state.handled.append(msg)
        return SimpleNamespace(handled=True, text="Hello.", opted_out=False)

    monkeypatch.setattr(omnichannel_service, "handle_inbound", handle)

    app = FastAPI()
    app.include_router(voice_routes.router)
    app.dependency_overrides[get_db] = lambda: db
    state.client = TestClient(app)
    return state


def _post(state, path: str, form: dict):
    signature = RequestValidator(AUTH_TOKEN).compute_signature(BASE + path, form)
    return state.client.post(path, data=form, headers={"x-twilio-signature": signature})


def _inbound_form(call_sid: str = "CA" + "1" * 32) -> dict:
    return {"To": BUSINESS, "From": CALLER, "CallSid": call_sid}


def _used_minutes(state) -> int:
    config = guardrails.load_guardrails()
    return asyncio.run(
        guardrails.org_used_minutes(
            state.db, organization_id=state.org_id, config=config
        )
    )


def _seed_usage(state, *, reserved: int, started_at=None, sid=None):
    state.db.usage_rows.append(
        SimpleNamespace(
            organization_id=state.org_id,
            twilio_call_sid=sid or ("CA" + uuid.uuid4().hex[:32]),
            reserved_minutes=reserved,
            started_at=started_at or datetime.now(timezone.utc),
        )
    )


# ── admission under the caps ─────────────────────────────────────────────────


def test_inbound_call_under_cap_is_answered_and_metered(harness):
    response = _post(harness, INBOUND, _inbound_form())

    assert response.status_code == 200
    assert twiml.GREETING_TEXT in response.text
    assert "<Gather" in response.text
    assert len(harness.db.usage_rows) == 1
    row = harness.db.usage_rows[0]
    assert row.organization_id == harness.org_id
    assert row.twilio_call_sid == "CA" + "1" * 32
    # Maximum call length (300s default) reserved in full.
    assert row.reserved_minutes == 5
    assert _used_minutes(harness) == 5


def test_inbound_call_exactly_filling_the_minute_cap_is_answered(harness):
    harness.db.attempt_rows = [("completed", 95 * 60)]
    response = _post(harness, INBOUND, _inbound_form())
    assert twiml.GREETING_TEXT in response.text
    assert _used_minutes(harness) == 100


# ── refusal at the caps and switches ─────────────────────────────────────────


def test_inbound_call_over_minute_cap_is_refused_and_not_metered(harness):
    harness.db.attempt_rows = [("completed", 96 * 60)]
    response = _post(harness, INBOUND, _inbound_form())

    assert response.status_code == 200
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert "<Hangup" in response.text
    assert "<Gather" not in response.text
    assert harness.db.usage_rows == []


def test_inbound_minutes_alone_can_exhaust_the_minute_cap(harness):
    _seed_usage(harness, reserved=96)
    response = _post(harness, INBOUND, _inbound_form())
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert len(harness.db.usage_rows) == 1  # only the seeded row


def test_inbound_call_over_spend_cap_is_refused(harness, monkeypatch):
    _set_env(monkeypatch, {**PILOT_ENV, "VOICE_CALLING_ORG_MINUTE_CAP": "10000"})
    # 96 used + 5 reserved = 101 minutes at Rs 15 = Rs 1515 > Rs 1500.
    harness.db.attempt_rows = [("completed", 96 * 60)]
    response = _post(harness, INBOUND, _inbound_form())

    assert twiml.UNAVAILABLE_TEXT in response.text
    assert harness.db.usage_rows == []


def test_kill_switch_refuses_inbound_call(harness, monkeypatch):
    _set_env(monkeypatch, {**PILOT_ENV, "VOICE_CALLING_KILL_SWITCH": "true"})
    response = _post(harness, INBOUND, _inbound_form())
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert harness.db.usage_rows == []


def test_calling_disabled_refuses_inbound_call(harness, monkeypatch):
    _set_env(monkeypatch, {})
    response = _post(harness, INBOUND, _inbound_form())
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert harness.db.usage_rows == []


def test_inbound_call_without_call_sid_is_refused(harness):
    form = {"To": BUSINESS, "From": CALLER}
    response = _post(harness, INBOUND, form)
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert harness.db.usage_rows == []


# ── idempotency ──────────────────────────────────────────────────────────────


def test_retried_inbound_webhook_does_not_double_count(harness):
    first = _post(harness, INBOUND, _inbound_form())
    second = _post(harness, INBOUND, _inbound_form())

    assert twiml.GREETING_TEXT in first.text
    assert twiml.GREETING_TEXT in second.text
    assert len(harness.db.usage_rows) == 1
    assert _used_minutes(harness) == 5


def test_distinct_inbound_calls_each_meter(harness):
    _post(harness, INBOUND, _inbound_form("CA" + "1" * 32))
    _post(harness, INBOUND, _inbound_form("CA" + "2" * 32))
    assert len(harness.db.usage_rows) == 2
    assert _used_minutes(harness) == 10


def test_call_sid_metered_to_another_organization_is_refused(harness):
    other_org = uuid.uuid4()
    harness.db.usage_rows.append(
        SimpleNamespace(
            organization_id=other_org,
            twilio_call_sid="CA" + "9" * 32,
            reserved_minutes=5,
            started_at=datetime.now(timezone.utc),
        )
    )
    reason = asyncio.run(
        guardrails.admit_inbound_call(
            harness.db,
            organization_id=harness.org_id,
            call_sid="CA" + "9" * 32,
        )
    )
    assert reason is not None


def test_inbound_usage_outside_the_cap_window_no_longer_counts(harness):
    _seed_usage(
        harness,
        reserved=1000,
        started_at=datetime.now(timezone.utc) - timedelta(days=31),
    )
    response = _post(harness, INBOUND, _inbound_form())
    assert twiml.GREETING_TEXT in response.text
    assert _used_minutes(harness) == 5


# ── fail closed when metering cannot be verified or recorded ────────────────


def test_metering_commit_failure_refuses_the_call(harness):
    harness.db.fail_commit = True
    response = _post(harness, INBOUND, _inbound_form())
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert twiml.GREETING_TEXT not in response.text
    assert harness.db.usage_rows == []


def test_unverifiable_usage_refuses_the_call(harness):
    harness.db.fail_execute = True
    response = _post(harness, INBOUND, _inbound_form())
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert harness.db.usage_rows == []


# ── speech turns ─────────────────────────────────────────────────────────────


def test_metered_inbound_turn_is_served(harness):
    _post(harness, INBOUND, _inbound_form())
    form = {**_inbound_form(), "SpeechResult": "What are your hours?"}
    response = _post(harness, GATHER, form)
    assert response.status_code == 200
    assert len(harness.handled) == 1


def test_unmetered_inbound_turn_is_refused(harness):
    form = {**_inbound_form(), "SpeechResult": "What are your hours?"}
    response = _post(harness, GATHER, form)
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert harness.handled == []


def test_inbound_turn_past_maximum_call_length_ends_the_call(harness):
    _seed_usage(
        harness,
        reserved=5,
        sid="CA" + "1" * 32,
        started_at=datetime.now(timezone.utc) - timedelta(seconds=301),
    )
    form = {**_inbound_form(), "SpeechResult": "Still there?"}
    response = _post(harness, GATHER, form)
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert harness.handled == []


def test_kill_switch_ends_metered_inbound_call_at_next_turn(harness, monkeypatch):
    _post(harness, INBOUND, _inbound_form())
    _set_env(monkeypatch, {**PILOT_ENV, "VOICE_CALLING_KILL_SWITCH": "true"})
    form = {**_inbound_form(), "SpeechResult": "Hello?"}
    response = _post(harness, GATHER, form)
    assert twiml.UNAVAILABLE_TEXT in response.text
    assert harness.handled == []


# ── inbound usage binds outbound dialing too ─────────────────────────────────


def test_inbound_usage_blocks_outbound_reservation_at_cap(harness):
    _seed_usage(harness, reserved=96)
    reason = asyncio.run(
        guardrails.check_org_caps(
            harness.db, organization_id=harness.org_id, reserve=True
        )
    )
    assert reason is not None and "minute cap" in reason
