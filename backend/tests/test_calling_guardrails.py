"""Calling guardrails: fail-closed defaults, kill switch, hard minute/spend caps.

No test places a real call. Provider requests go to an httpx mock transport,
and usage checks run against an in-memory fake session.
"""

from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest

from app.api.voice import routes as voice_routes
from app.services.calls import campaign_service as svc
from app.services.calls import guardrails
from app.services.calls.campaign_service import CallingNotConfigured
from app.services.voice import twiml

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


# ── fail-closed configuration ────────────────────────────────────────────────


def test_calling_is_off_by_default():
    config = guardrails.load_guardrails({})
    assert config.enabled is False
    assert guardrails.config_block_reason({}) is not None
    assert any("VOICE_CALLING_ENABLED" in p for p in config.problems)
    assert any("VOICE_CALLING_ORG_MINUTE_CAP" in p for p in config.problems)
    assert any("VOICE_CALLING_ORG_SPEND_CAP_INR" in p for p in config.problems)


def test_enabled_without_caps_is_still_blocked():
    env = {"VOICE_CALLING_ENABLED": "true"}
    assert guardrails.config_block_reason(env) is not None


@pytest.mark.parametrize(
    "override",
    [
        {"VOICE_CALLING_ENABLED": "yes"},
        {"VOICE_CALLING_ENABLED": "1"},
        {"VOICE_CALLING_ORG_MINUTE_CAP": "0"},
        {"VOICE_CALLING_ORG_MINUTE_CAP": "-5"},
        {"VOICE_CALLING_ORG_MINUTE_CAP": "many"},
        {"VOICE_CALLING_ORG_SPEND_CAP_INR": "0"},
        {"VOICE_CALLING_ORG_SPEND_CAP_INR": "free"},
        {"VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR": ""},
        {"VOICE_CALLING_MAX_CALL_SECONDS": "10"},
        {"VOICE_CALLING_MAX_CALL_SECONDS": "86400"},
        {"VOICE_CALLING_CAP_WINDOW_DAYS": "0"},
        {"VOICE_CALLING_CAP_WINDOW_DAYS": "9999"},
    ],
)
def test_invalid_guardrail_values_block_calling(override):
    env = {**PILOT_ENV, **override}
    assert guardrails.config_block_reason(env) is not None


def test_pilot_configuration_is_accepted_with_safe_defaults():
    config = guardrails.load_guardrails(PILOT_ENV)
    assert config.problems == ()
    assert config.max_call_seconds == 300
    assert config.reservation_minutes == 5
    assert config.cap_window_days == 30
    assert guardrails.config_block_reason(PILOT_ENV) is None


def test_kill_switch_overrides_enable_and_caps():
    env = {**PILOT_ENV, "VOICE_CALLING_KILL_SWITCH": "true"}
    config = guardrails.load_guardrails(env)
    assert config.kill_switch is True
    assert config.problems[0].startswith("VOICE_CALLING_KILL_SWITCH")
    assert guardrails.config_block_reason(env) is not None


# ── cap arithmetic ───────────────────────────────────────────────────────────


def test_minute_cap_counts_the_reservation_for_the_next_call():
    config = guardrails.load_guardrails(PILOT_ENV)
    # 95 used + 5 reserved = 100: exactly at the cap, allowed.
    assert (
        guardrails.cap_block_reason(config, used_minutes=95, reserve_minutes=5) is None
    )
    # 96 used + 5 reserved would pass the cap: blocked before dialing.
    reason = guardrails.cap_block_reason(config, used_minutes=96, reserve_minutes=5)
    assert reason is not None and "minute cap" in reason


def test_spend_cap_binds_even_when_minutes_remain():
    env = {**PILOT_ENV, "VOICE_CALLING_ORG_MINUTE_CAP": "10000"}
    config = guardrails.load_guardrails(env)
    # 96 + 5 = 101 minutes at Rs 15 = Rs 1515, past the Rs 1500 spend cap.
    reason = guardrails.cap_block_reason(config, used_minutes=96, reserve_minutes=5)
    assert reason is not None and "spend cap" in reason
    assert (
        guardrails.cap_block_reason(config, used_minutes=95, reserve_minutes=5) is None
    )


@pytest.mark.parametrize(
    "status,duration,expected",
    [
        ("completed", 61, 2),  # billed minutes round up
        ("completed", 60, 1),
        ("completed", 0, 0),
        ("failed", 0, 0),
        ("failed", None, 0),
        ("calling", None, 5),  # in progress: full reservation
        ("completed", None, 5),  # unknown length: full reservation
    ],
)
def test_billed_minutes_counts_unknown_usage_at_the_maximum(status, duration, expected):
    assert (
        guardrails.billed_minutes(
            status=status, duration_seconds=duration, reservation_minutes=5
        )
        == expected
    )


class _FakeUsageSession:
    def __init__(self, rows):
        self.rows = rows

    async def execute(self, stmt, *_args, **_kwargs):
        if "inbound_call_usage" in str(stmt):
            return SimpleNamespace(all=lambda: [])
        return SimpleNamespace(all=lambda: self.rows)


def test_check_org_caps_uses_recorded_usage(monkeypatch):
    _set_env(monkeypatch, PILOT_ENV)
    org_id = uuid.uuid4()
    # 90 completed minutes + one in-progress reservation of 5 = 95 used;
    # reserving 5 more reaches exactly 100 and is allowed.
    session = _FakeUsageSession([("completed", 90 * 60), ("calling", None)])
    assert (
        asyncio.run(
            guardrails.check_org_caps(session, organization_id=org_id, reserve=True)
        )
        is None
    )
    # One more completed minute tips the next reservation past the cap.
    session = _FakeUsageSession([("completed", 91 * 60), ("calling", None)])
    reason = asyncio.run(
        guardrails.check_org_caps(session, organization_id=org_id, reserve=True)
    )
    assert reason is not None and "minute cap" in reason
    # Continuing an already-counted call needs no new reservation.
    assert (
        asyncio.run(
            guardrails.check_org_caps(session, organization_id=org_id, reserve=False)
        )
        is None
    )


def test_check_org_caps_blocks_when_kill_switch_is_on(monkeypatch):
    _set_env(monkeypatch, {**PILOT_ENV, "VOICE_CALLING_KILL_SWITCH": "true"})
    reason = asyncio.run(
        guardrails.check_org_caps(
            _FakeUsageSession([]), organization_id=uuid.uuid4(), reserve=True
        )
    )
    assert reason is not None and "KILL_SWITCH" in reason


# ── dial path integration ────────────────────────────────────────────────────


def _provider_cfg():
    return SimpleNamespace(
        twilio_account_sid="AC00000000000000000000000000000000",
        twilio_auth_token="test-auth-token",
        twilio_phone_number="+15550001111",
        public_api_base_url="https://api.example.test",
    )


@pytest.fixture
def mock_twilio(monkeypatch):
    original = httpx.AsyncClient
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201, json={"sid": "CA" + "1" * 32})

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return original(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    return requests


def test_place_call_refuses_when_calling_is_off(monkeypatch, mock_twilio):
    _set_env(monkeypatch, {})
    monkeypatch.setattr(svc, "get_channels_config", _provider_cfg)
    with pytest.raises(CallingNotConfigured) as exc:
        asyncio.run(
            svc.place_call(SimpleNamespace(id=uuid.uuid4()), to_number="+14155550123")
        )
    assert exc.value.status_code == 503
    assert mock_twilio == []


def test_place_call_refuses_when_kill_switch_is_on(monkeypatch, mock_twilio):
    _set_env(monkeypatch, {**PILOT_ENV, "VOICE_CALLING_KILL_SWITCH": "true"})
    monkeypatch.setattr(svc, "get_channels_config", _provider_cfg)
    with pytest.raises(CallingNotConfigured):
        asyncio.run(
            svc.place_call(SimpleNamespace(id=uuid.uuid4()), to_number="+14155550123")
        )
    assert mock_twilio == []


def test_place_call_enforces_time_limit_and_no_recording(monkeypatch, mock_twilio):
    _set_env(monkeypatch, {**PILOT_ENV, "VOICE_CALLING_MAX_CALL_SECONDS": "180"})
    monkeypatch.setattr(svc, "get_channels_config", _provider_cfg)
    asyncio.run(
        svc.place_call(SimpleNamespace(id=uuid.uuid4()), to_number="+14155550123")
    )
    form = {k: v[0] for k, v in parse_qs(mock_twilio[0].content.decode()).items()}
    assert form["TimeLimit"] == "180"
    assert form["Record"] == "false"


# ── voice webhook integration and disclosure ─────────────────────────────────


def test_voice_routes_block_when_kill_switch_is_on(monkeypatch):
    _set_env(monkeypatch, {**PILOT_ENV, "VOICE_CALLING_KILL_SWITCH": "true"})
    assert voice_routes._calling_blocked_by_config() is True
    _set_env(monkeypatch, PILOT_ENV)
    assert voice_routes._calling_blocked_by_config() is False
    _set_env(monkeypatch, {})
    assert voice_routes._calling_blocked_by_config() is True


def test_greetings_disclose_ai_and_transcription():
    assert "AI assistant" in twiml.GREETING_TEXT
    assert "transcribed and stored" in twiml.GREETING_TEXT
    outbound = voice_routes._OUTBOUND_GREETING.format(name="Ada Assistant")
    assert "AI assistant" in outbound
    assert "transcribed and stored" in outbound
    assert "say stop" in outbound


def test_spend_estimate_uses_decimal_arithmetic():
    config = guardrails.load_guardrails(
        {**PILOT_ENV, "VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR": "11.57"}
    )
    assert config.estimated_cost_per_minute_inr == Decimal("11.57")
