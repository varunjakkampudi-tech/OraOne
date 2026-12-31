"""Twilio API key auth: REST preference, auth-token fallback, webhook honesty.

REST calls (placing/fetching calls, sending messages) prefer the API key
pair when both halves are set and fall back to account SID + auth token.
Webhook signature validation is unchanged: ``X-Twilio-Signature`` is an
HMAC computed with the account auth token, so an API key secret can never
validate it and every webhook keeps failing closed without the token.
Everything external is mocked; no test sends a request to Twilio.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from provider_stream_fakes import stream_of
from twilio.request_validator import RequestValidator

from app.core.config_registry import BY_NAME
from app.core.startup_checks import find_configuration_problems
from app.services.calls import campaign_service as svc
from app.services.channels import adapters
from app.services.channels.config import (
    ChannelsConfig,
    twilio_env_configured,
    twilio_rest_credentials,
)
from app.services.channels_service import verification
from app.services.platform_admin.secrets import _SECRET_CATALOG

ACCOUNT_SID = "AC" + "0" * 32
AUTH_TOKEN = "unitfake-auth-token-value"
API_KEY_SID = "SK" + "1" * 32
API_KEY_SECRET = "unitfake-api-key-secret-value"
PUBLIC_BASE = "https://api.example.test"


def _cfg(**overrides):
    base = {
        "twilio_account_sid": ACCOUNT_SID,
        "twilio_auth_token": AUTH_TOKEN,
        "twilio_api_key_sid": "",
        "twilio_api_key_secret": "",
        "twilio_phone_number": "+15550001111",
        "public_api_base_url": PUBLIC_BASE,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _api_cfg(**overrides):
    return _cfg(
        twilio_api_key_sid=API_KEY_SID,
        twilio_api_key_secret=API_KEY_SECRET,
        **overrides,
    )


# ── credential selection ────────────────────────────────────────────────────


def test_api_key_pair_is_preferred_for_rest():
    assert twilio_rest_credentials(_api_cfg()) == (API_KEY_SID, API_KEY_SECRET)


def test_auth_token_pair_is_the_rest_fallback():
    assert twilio_rest_credentials(_cfg()) == (ACCOUNT_SID, AUTH_TOKEN)


@pytest.mark.parametrize(
    "overrides",
    [
        {"twilio_api_key_sid": API_KEY_SID},
        {"twilio_api_key_secret": API_KEY_SECRET},
    ],
)
def test_half_an_api_key_falls_back_to_the_auth_token(overrides):
    assert twilio_rest_credentials(_cfg(**overrides)) == (ACCOUNT_SID, AUTH_TOKEN)


def test_no_credentials_means_no_rest_auth():
    cfg = _cfg(twilio_account_sid="", twilio_auth_token="")
    assert twilio_rest_credentials(cfg) is None


def test_api_key_alone_still_gives_rest_auth_but_not_signature_readiness():
    cfg = _api_cfg(twilio_auth_token="")
    assert twilio_rest_credentials(cfg) == (API_KEY_SID, API_KEY_SECRET)


def test_namespace_without_api_key_fields_keeps_auth_token_behaviour():
    legacy = SimpleNamespace(
        twilio_account_sid=ACCOUNT_SID, twilio_auth_token=AUTH_TOKEN
    )
    assert twilio_rest_credentials(legacy) == (ACCOUNT_SID, AUTH_TOKEN)


def test_channels_config_reads_api_key_env_and_splits_rest_from_signature(
    monkeypatch,
):
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", ACCOUNT_SID)
    monkeypatch.setenv("TWILIO_API_KEY_SID", API_KEY_SID)
    monkeypatch.setenv("TWILIO_API_KEY_SECRET", API_KEY_SECRET)
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    cfg = ChannelsConfig()
    assert cfg.twilio_rest_auth == (API_KEY_SID, API_KEY_SECRET)
    assert cfg.twilio_rest_configured is True
    assert cfg.twilio_configured is True  # REST-ready only
    # The API key secret cannot verify webhook signatures.
    assert cfg.twilio_signature_configured is False

    monkeypatch.setenv("TWILIO_AUTH_TOKEN", AUTH_TOKEN)
    cfg = ChannelsConfig()
    assert cfg.twilio_signature_configured is True
    assert cfg.twilio_rest_auth == (API_KEY_SID, API_KEY_SECRET)


def test_rest_configured_still_needs_the_account_sid_for_urls(monkeypatch):
    monkeypatch.delenv("TWILIO_ACCOUNT_SID", raising=False)
    monkeypatch.setenv("TWILIO_API_KEY_SID", API_KEY_SID)
    monkeypatch.setenv("TWILIO_API_KEY_SECRET", API_KEY_SECRET)
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", AUTH_TOKEN)
    cfg = ChannelsConfig()
    assert cfg.twilio_rest_auth == (API_KEY_SID, API_KEY_SECRET)
    assert cfg.twilio_rest_configured is False
    assert cfg.twilio_configured is False


@pytest.mark.parametrize(
    "env,expected",
    [
        ({}, False),
        ({"TWILIO_ACCOUNT_SID": ACCOUNT_SID}, False),
        (
            {"TWILIO_ACCOUNT_SID": ACCOUNT_SID, "TWILIO_AUTH_TOKEN": AUTH_TOKEN},
            True,
        ),
        (
            {
                "TWILIO_ACCOUNT_SID": ACCOUNT_SID,
                "TWILIO_API_KEY_SID": API_KEY_SID,
                "TWILIO_API_KEY_SECRET": API_KEY_SECRET,
            },
            False,  # no auth token: webhooks could never be verified
        ),
        (
            {
                "TWILIO_ACCOUNT_SID": ACCOUNT_SID,
                "TWILIO_AUTH_TOKEN": AUTH_TOKEN,
                "TWILIO_API_KEY_SID": API_KEY_SID,
                "TWILIO_API_KEY_SECRET": API_KEY_SECRET,
            },
            True,
        ),
        (
            {
                "TWILIO_ACCOUNT_SID": ACCOUNT_SID,
                "TWILIO_AUTH_TOKEN": AUTH_TOKEN,
                "TWILIO_API_KEY_SID": API_KEY_SID,
            },
            False,  # half an API key pair
        ),
    ],
)
def test_twilio_env_configured_is_honest(env, expected):
    assert twilio_env_configured(env) is expected


# ── webhook signatures still need the auth token ────────────────────────────


def test_signature_validates_with_auth_token_never_with_api_key_secret():
    url = PUBLIC_BASE + "/api/voice/status"
    form = {"CallSid": "CA123", "CallStatus": "completed"}
    signature = RequestValidator(AUTH_TOKEN).compute_signature(url, form)
    assert adapters.verify_twilio_signature(AUTH_TOKEN, url, form, signature)
    assert not adapters.verify_twilio_signature(API_KEY_SECRET, url, form, signature)
    assert not adapters.verify_twilio_signature("", url, form, signature)


# ── calling configuration gate ──────────────────────────────────────────────


def test_calling_with_api_key_and_auth_token_is_configured(monkeypatch):
    monkeypatch.setattr(svc, "get_channels_config", lambda: _api_cfg())
    assert svc.missing_calling_config() == []


def test_calling_with_auth_token_only_is_configured(monkeypatch):
    monkeypatch.setattr(svc, "get_channels_config", lambda: _cfg())
    assert svc.missing_calling_config() == []


def test_calling_with_api_key_but_no_auth_token_names_the_auth_token(monkeypatch):
    monkeypatch.setattr(
        svc, "get_channels_config", lambda: _api_cfg(twilio_auth_token="")
    )
    missing = svc.missing_calling_config()
    assert len(missing) == 1
    assert missing[0].startswith("TWILIO_AUTH_TOKEN")
    assert "API key cannot verify" in missing[0]
    # Names only: no credential value is ever echoed.
    assert API_KEY_SECRET not in missing[0]
    assert API_KEY_SID not in missing[0]


def test_calling_without_any_credentials_names_everything_missing(monkeypatch):
    monkeypatch.setattr(
        svc,
        "get_channels_config",
        lambda: _cfg(
            twilio_account_sid="",
            twilio_auth_token="",
            twilio_phone_number="",
            public_api_base_url="",
        ),
    )
    missing = svc.missing_calling_config()
    assert "TWILIO_ACCOUNT_SID" in missing
    assert any("TWILIO_API_KEY_SID" in item for item in missing)
    assert "TWILIO_PHONE_NUMBER" in missing
    assert "PUBLIC_API_BASE_URL" in missing


# ── REST call sites use the preferred pair, account SID stays in the URL ───


def _recording_stream(monkeypatch, status_code=201, payload=None):
    seen = {}

    class _Resp:
        def __init__(self):
            self.status_code = status_code

        def json(self):
            return payload or {}

    async def fake(self, url, data=None, auth=None, **_):
        seen.update(url=url, data=data, auth=auth)
        return _Resp()

    monkeypatch.setattr(httpx.AsyncClient, "stream", stream_of(fake))
    return seen


def test_place_call_authenticates_with_api_key_and_keeps_account_in_url(
    monkeypatch,
):
    monkeypatch.setattr(svc, "get_channels_config", lambda: _api_cfg())
    seen = _recording_stream(monkeypatch, payload={"sid": "CA-42"})
    attempt = SimpleNamespace(id=uuid.uuid4())
    sid = asyncio.run(svc.place_call(attempt, to_number="+14155550123"))
    assert sid == "CA-42"
    assert seen["auth"] == (API_KEY_SID, API_KEY_SECRET)
    assert seen["url"] == (
        f"https://api.twilio.com/2010-04-01/Accounts/{ACCOUNT_SID}/Calls.json"
    )


def test_fetch_call_status_authenticates_with_api_key(monkeypatch):
    monkeypatch.setattr(svc, "get_channels_config", lambda: _api_cfg())
    seen = _recording_stream(
        monkeypatch, status_code=200, payload={"status": "completed"}
    )
    status = asyncio.run(svc.fetch_call_status("CA123"))
    assert status == "completed"
    assert seen["auth"] == (API_KEY_SID, API_KEY_SECRET)
    assert f"/Accounts/{ACCOUNT_SID}/Calls/CA123.json" in seen["url"]


def test_fetch_call_status_works_with_api_key_when_auth_token_absent(monkeypatch):
    # The lookup is a REST call; only webhook verification needs the token.
    monkeypatch.setattr(
        svc, "get_channels_config", lambda: _api_cfg(twilio_auth_token="")
    )
    seen = _recording_stream(
        monkeypatch, status_code=200, payload={"status": "in-progress"}
    )
    assert asyncio.run(svc.fetch_call_status("CA123")) == "in-progress"
    assert seen["auth"] == (API_KEY_SID, API_KEY_SECRET)


@pytest.mark.asyncio
async def test_messaging_send_authenticates_with_api_key(monkeypatch):
    monkeypatch.setattr(adapters, "get_channels_config", lambda: _api_cfg())
    seen = _recording_stream(monkeypatch)
    parsed = adapters.TwilioMessagingAdapter().parse(
        form={
            "From": "+447700900123",
            "To": "+15550001111",
            "Body": "hi",
            "MessageSid": "SM0001",
        },
        json=None,
        headers={},
        params={},
    )
    ok = await adapters.TwilioMessagingAdapter().send(
        binding=SimpleNamespace(phone_number=None), parsed=parsed, text="hello"
    )
    assert ok is True
    assert seen["auth"] == (API_KEY_SID, API_KEY_SECRET)
    assert f"/Accounts/{ACCOUNT_SID}/Messages.json" in seen["url"]


@pytest.mark.asyncio
async def test_verification_sms_authenticates_with_api_key(monkeypatch):
    monkeypatch.setattr(
        "app.services.channels.config.get_channels_config", lambda: _api_cfg()
    )
    seen = _recording_stream(monkeypatch)
    ok = await verification._deliver_code_sms("+14155550123", "123456")
    assert ok is True
    assert seen["auth"] == (API_KEY_SID, API_KEY_SECRET)
    assert f"/Accounts/{ACCOUNT_SID}/Messages.json" in seen["url"]


# ── startup checks ──────────────────────────────────────────────────────────


def _startup_env(**extra):
    env = {
        "ENVIRONMENT": "production",
        "JWT_SECRET_KEY": "unitfake-jwt-secret-value-0123456789",
        "OPENROUTER_API_KEY": "unitfake-openrouter-value",
        "RESEND_API_KEY": "re_unitfake_value",
        "RESEND_FROM": "OraOne <auth@oraone.in>",
        "LEGAL_TERMS_VERSION": "2026-12-21",
        "LEGAL_PRIVACY_VERSION": "2026-12-21",
        "LEGAL_MARKETING_VERSION": "2026-12-21",
        "INTEGRATIONS_ENCRYPTION_KEY": "BwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwc=",
    }
    env.update(extra)
    return env


def test_startup_accepts_api_key_pair_alongside_auth_token():
    env = _startup_env(
        TWILIO_ACCOUNT_SID=ACCOUNT_SID,
        TWILIO_AUTH_TOKEN=AUTH_TOKEN,
        TWILIO_API_KEY_SID=API_KEY_SID,
        TWILIO_API_KEY_SECRET=API_KEY_SECRET,
        PUBLIC_API_BASE_URL=PUBLIC_BASE,
    )
    assert find_configuration_problems(env) == []


def test_startup_refuses_api_key_without_auth_token():
    env = _startup_env(
        TWILIO_ACCOUNT_SID=ACCOUNT_SID,
        TWILIO_API_KEY_SID=API_KEY_SID,
        TWILIO_API_KEY_SECRET=API_KEY_SECRET,
        PUBLIC_API_BASE_URL=PUBLIC_BASE,
    )
    problems = find_configuration_problems(env)
    assert len(problems) == 1
    assert problems[0].startswith("TWILIO_AUTH_TOKEN")
    assert API_KEY_SECRET not in problems[0]


@pytest.mark.parametrize(
    "extra,missing_half",
    [
        ({"TWILIO_API_KEY_SID": API_KEY_SID}, "TWILIO_API_KEY_SECRET"),
        ({"TWILIO_API_KEY_SECRET": API_KEY_SECRET}, "TWILIO_API_KEY_SID"),
    ],
)
def test_startup_refuses_half_an_api_key_pair(extra, missing_half):
    env = _startup_env(
        TWILIO_ACCOUNT_SID=ACCOUNT_SID,
        TWILIO_AUTH_TOKEN=AUTH_TOKEN,
        PUBLIC_API_BASE_URL=PUBLIC_BASE,
        **extra,
    )
    problems = find_configuration_problems(env)
    assert len(problems) == 1
    assert problems[0].startswith(missing_half)
    assert API_KEY_SECRET not in problems[0]


# ── registry, secrets inventory, provider check ─────────────────────────────


def test_registry_lists_api_key_pair_with_secret_masking():
    assert BY_NAME["TWILIO_API_KEY_SID"].group == "Twilio"
    assert BY_NAME["TWILIO_API_KEY_SID"].kind == "plain"
    assert BY_NAME["TWILIO_API_KEY_SECRET"].group == "Twilio"
    assert BY_NAME["TWILIO_API_KEY_SECRET"].kind == "secret"
    assert "cannot" in BY_NAME["TWILIO_API_KEY_SECRET"].description


def test_secrets_catalog_lists_api_key_pair():
    keys = [key for key, _category, _label in _SECRET_CATALOG]
    assert "TWILIO_API_KEY_SID" in keys
    assert "TWILIO_API_KEY_SECRET" in keys


def _provider_check():
    script = (
        Path(__file__).resolve().parents[1] / "scripts" / "check_provider_config.py"
    )
    spec = importlib.util.spec_from_file_location("check_provider_config", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _provider_env(**extra):
    env = {
        "OPENROUTER_API_KEY": "sk-or-unitfake00000000000000000001",
        "RESEND_API_KEY": "re_unitfake000000000000000000000001",
        "RESEND_FROM": "OraOne <auth@oraone.in>",
    }
    env.update(extra)
    return env


def test_provider_check_accepts_api_key_pair_with_auth_token():
    check = _provider_check()
    report = check.evaluate(
        _provider_env(
            TWILIO_ACCOUNT_SID="AC" + "1" * 32,
            TWILIO_AUTH_TOKEN=AUTH_TOKEN,
            TWILIO_API_KEY_SID=API_KEY_SID,
            TWILIO_API_KEY_SECRET=API_KEY_SECRET,
            TWILIO_PHONE_NUMBER="+14155550123",
            PUBLIC_API_BASE_URL=PUBLIC_BASE,
        ),
        {"twilio"},
    )
    assert report.problems == []
    rendered = "\n".join(report.lines)
    assert "REST auth via API key pair" in rendered
    assert API_KEY_SECRET not in rendered
    assert AUTH_TOKEN not in rendered


def test_provider_check_flags_api_key_without_auth_token_and_half_pair():
    check = _provider_check()
    report = check.evaluate(
        _provider_env(
            TWILIO_ACCOUNT_SID="AC" + "1" * 32,
            TWILIO_API_KEY_SID=API_KEY_SID,
            PUBLIC_API_BASE_URL=PUBLIC_BASE,
        ),
        set(),
    )
    assert any(
        p.startswith("twilio:")
        and "TWILIO_AUTH_TOKEN" in p
        and "TWILIO_API_KEY_SECRET" in p
        for p in report.problems
    )
