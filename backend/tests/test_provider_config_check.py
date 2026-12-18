"""Dry-run provider config check: presence/format only, no network, no values.

The checker in ``backend/scripts/check_provider_config.py`` is the operator's
pre-live-test gate. These tests pin its contract: half-configured providers
are problems, cleanly-off optional providers are not, required providers
(OpenRouter + mail) always are, and no setting value ever appears in output.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_provider_config.py"
_spec = importlib.util.spec_from_file_location("check_provider_config", _SCRIPT)
assert _spec is not None and _spec.loader is not None
check = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = check
_spec.loader.exec_module(check)

FAKE_OPENROUTER = "sk-or-unitfake0000000000000000000001"
FAKE_RESEND = "re_unitfake000000000000000000000001"


def base_env(**extra: str) -> dict[str, str]:
    env = {
        "OPENROUTER_API_KEY": FAKE_OPENROUTER,
        "RESEND_API_KEY": FAKE_RESEND,
        "RESEND_FROM": "OraOne <auth@oraone.in>",
    }
    env.update(extra)
    return env


def test_required_providers_configured_and_optionals_off_is_clean():
    report = check.evaluate(base_env(), set())
    assert report.problems == []
    assert {"openrouter", "resend"} <= report.configured


def test_missing_openrouter_and_mail_are_problems():
    report = check.evaluate({}, set())
    assert any(p.startswith("openrouter:") for p in report.problems)
    assert any(p.startswith("mail:") for p in report.problems)


def test_smtp_can_satisfy_the_mail_requirement():
    env = base_env(
        RESEND_API_KEY="",
        SMTP_HOST="smtp.unitfake.invalid",
        SMTP_USER="mailer@unitfake.invalid",
        SMTP_PASSWORD="unitfake-smtp-value",
        SMTP_PORT="465",
        SMTP_USE_SSL="true",
    )
    report = check.evaluate(env, set())
    assert report.problems == []
    assert "smtp" in report.configured


@pytest.mark.parametrize(
    "extra,provider",
    [
        ({"META_WHATSAPP_ACCESS_TOKEN": "unitfake-token"}, "whatsapp"),
        ({"META_INSTAGRAM_ACCESS_TOKEN": "unitfake-token"}, "instagram"),
        ({"TWILIO_ACCOUNT_SID": "AC" + "0" * 32}, "twilio"),
        ({"ELEVENLABS_API_KEY": "unitfake-key"}, "elevenlabs"),
        ({"ELEVENLABS_VOICE_ID": "AbCd1234EfGh"}, "elevenlabs"),
        ({"TURNSTILE_SECRET_KEY": "unitfake-secret"}, "turnstile"),
        ({"TURNSTILE_SITE_KEY": "unitfake-site"}, "turnstile"),
        ({"SMTP_HOST": "smtp.unitfake.invalid"}, "smtp"),
    ],
)
def test_half_configured_provider_is_a_problem(extra, provider):
    report = check.evaluate(base_env(**extra), set())
    assert any(p.startswith(f"{provider}:") for p in report.problems)


def test_fully_configured_optional_providers_pass():
    env = base_env(
        META_WHATSAPP_ACCESS_TOKEN="unitfake-token",
        META_WHATSAPP_APP_SECRET="unitfake-app-secret",
        META_WHATSAPP_VERIFY_TOKEN="unitfake-verify-token-123456",
        META_INSTAGRAM_ACCESS_TOKEN="unitfake-ig-token",
        TWILIO_ACCOUNT_SID="AC" + "1" * 32,
        TWILIO_AUTH_TOKEN="unitfake-auth-token",
        TWILIO_PHONE_NUMBER="+14155550123",
        PUBLIC_API_BASE_URL="https://oraone.in",
        ELEVENLABS_API_KEY="unitfake-key",
        ELEVENLABS_VOICE_ID="AbCd1234EfGh",
        REDIS_URL="redis://localhost:6379/0",
        TURNSTILE_SITE_KEY="unitfake-site",
        TURNSTILE_SECRET_KEY="unitfake-secret",
    )
    report = check.evaluate(
        env, {"whatsapp", "instagram", "twilio", "elevenlabs", "turnstile"}
    )
    assert report.problems == []


def test_twilio_requires_https_public_base_url():
    env = base_env(
        TWILIO_ACCOUNT_SID="AC" + "1" * 32,
        TWILIO_AUTH_TOKEN="unitfake-auth-token",
        PUBLIC_API_BASE_URL="http://oraone.in",
    )
    report = check.evaluate(env, set())
    assert any("PUBLIC_API_BASE_URL" in p for p in report.problems)


def test_malformed_elevenlabs_voice_id_is_a_problem():
    env = base_env(
        ELEVENLABS_API_KEY="unitfake-key",
        ELEVENLABS_VOICE_ID="not a voice id!",
        PUBLIC_API_BASE_URL="https://oraone.in",
    )
    report = check.evaluate(env, set())
    assert any(p.startswith("elevenlabs:") for p in report.problems)


def test_placeholder_values_do_not_count_as_configured():
    report = check.evaluate(base_env(OPENROUTER_API_KEY="your-openrouter-key"), set())
    assert any("placeholder" in p for p in report.problems)


def test_required_provider_off_is_a_problem():
    report = check.evaluate(base_env(), {"twilio"})
    assert any(p.startswith("twilio:") for p in report.problems)


def test_no_setting_value_ever_appears_in_output():
    env = base_env(
        META_WHATSAPP_ACCESS_TOKEN="unitfake-token",
        TWILIO_AUTH_TOKEN="unitfake-auth-token",
    )
    report = check.evaluate(env, set())
    rendered = "\n".join(report.lines + report.problems)
    for value in env.values():
        if value and "@" not in value:
            assert value not in rendered


def test_parse_env_file_and_mismatch_detection(tmp_path, capsys):
    root = tmp_path / "root.env"
    backend = tmp_path / "backend.env"
    root.write_text(
        f"OPENROUTER_API_KEY={FAKE_OPENROUTER}\nRESEND_API_KEY={FAKE_RESEND}\n"
    )
    backend.write_text("OPENROUTER_API_KEY=sk-or-differentfake00000000000002\n")
    code = check.main(["--env-file", str(root), "--env-file", str(backend)])
    out = capsys.readouterr().out
    assert code == 1
    assert "OPENROUTER_API_KEY differs" in out
    assert FAKE_OPENROUTER not in out
    assert FAKE_RESEND not in out


def test_main_clean_env_files_exit_zero(tmp_path, capsys):
    env_file = tmp_path / "backend.env"
    env_file.write_text(
        f"OPENROUTER_API_KEY={FAKE_OPENROUTER}\n"
        f"RESEND_API_KEY={FAKE_RESEND}\n"
        "RESEND_FROM=OraOne <auth@oraone.in>\n"
    )
    assert check.main(["--env-file", str(env_file)]) == 0
    assert FAKE_RESEND not in capsys.readouterr().out
