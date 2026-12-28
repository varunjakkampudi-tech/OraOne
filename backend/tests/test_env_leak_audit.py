"""Environment-leak audit regressions (28 Dec 2026).

Covers the gaps found by the backend security / env-leak audit:

- free-text scrubbing missed URL userinfo passwords, token-bearing URL
  path segments, JSON-shaped ``"password": "..."`` pairs and the
  credential shapes of providers this platform uses (Resend, Google,
  Meta, Twilio API keys, Telegram bot tokens);
- the admin configuration console accepted any value shape for any key,
  so a draft could retarget a credential-bearing endpoint at a
  plain-HTTP/private host, widen credentialed CORS, trust every proxy,
  enable development password sign-in in production, or disable a rate
  limit with an absurd number;
- production startup accepted a plain-HTTP provider base URL (the API
  key is sent there), placeholder optional secrets, and the public
  sequential test Fernet key;
- env templates are allowlisted in the secret scanner, so a test guards
  that secret-named template values stay empty or clearly placeholder.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path

import pytest

from app.core.config_registry import BY_NAME
from app.core.log_redaction import scrub_secrets, scrub_text
from app.core.startup_checks import find_configuration_problems
from app.services.config_console.common import ConfigConsoleError, _validate_value

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent

# Synthetic credential shapes only; none of these is a real credential.
FAKE_RESEND = "re_" + "Ab3dEf6h" * 3
FAKE_TELEGRAM = "123456789:" + "AAE" + "x7Y" * 10 + "z"
FAKE_GOOGLE_SECRET = "GOCSPX-" + "aB3dEf6h" * 3
FAKE_META = "EAA" + "aB3dEf6h" * 6
FAKE_TWILIO_KEY = "SK" + "0123456789abcdef" * 2


def test_scrub_text_removes_url_userinfo_and_path_tokens():
    text = (
        "connect https://svc:FAKEPASS99@db.example.test:5432/app failed; "
        f"webhook https://api.example.test/api/channels/telegram/{FAKE_TELEGRAM}/inbound "
        "share https://app.example.test/share/Ab3dEf6hJk9mNp2qRs5tUv done"
    )
    cleaned = scrub_text(text)
    assert "FAKEPASS99" not in cleaned
    assert "svc:" not in cleaned
    assert FAKE_TELEGRAM not in cleaned
    assert "Ab3dEf6hJk9mNp2qRs5tUv" not in cleaned
    # Host and ordinary route words stay readable for debugging.
    assert "db.example.test:5432/app" in cleaned
    assert "/api/channels/telegram/[redacted]/inbound" in cleaned


def test_scrub_text_removes_json_shaped_secrets():
    text = '{"password": "FAKEPASS99", "client_secret": "FAKESECRET7", "ok": 1}'
    cleaned = scrub_text(text)
    assert "FAKEPASS99" not in cleaned
    assert "FAKESECRET7" not in cleaned


@pytest.mark.parametrize(
    "fake",
    [FAKE_RESEND, FAKE_TELEGRAM, FAKE_GOOGLE_SECRET, FAKE_META, FAKE_TWILIO_KEY],
)
def test_scrubbers_remove_provider_credential_shapes(fake):
    assert fake not in scrub_text(f"provider said {fake} rejected")
    assert fake not in scrub_secrets(f"the key is {fake} for the sandbox")


def _validate(name: str, value: str, environment: str = "production") -> str:
    return _validate_value(value, key=BY_NAME[name], environment=environment)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("OPENROUTER_BASE_URL", "http://openrouter.ai/api/v1"),
        ("OPENROUTER_BASE_URL", "https://collector.example.test/v1"),
        ("OPENROUTER_BASE_URL", "https://169.254.169.254/latest"),
        ("FRONTEND_URL", "http://app.example.test"),
        ("FRONTEND_URL", "https://user:pass@app.example.test"),
        ("CORS_ORIGINS", "*"),
        ("CORS_ORIGINS", "http://app.example.test"),
        ("TRUSTED_PROXY_IPS", "0.0.0.0/0"),
        ("TRUSTED_PROXY_IPS", "not-an-ip"),
        ("ALLOW_DEV_PASSWORD_LOGIN", "true"),
        ("AUTHZ_ENFORCE_QUOTAS", "sometimes"),
        ("RATE_LIMIT_AUTH_PER_MINUTE", "999999999"),
        ("RATE_LIMIT_AUTH_PER_MINUTE", "0"),
        ("JWT_ACCESS_TTL_MINUTES", "100000"),
        ("SMTP_HOST", "https://mail.example.test:465"),
        ("REDIS_URL", "redis://cache.example.test:6379/0"),
        ("UPLOAD_DIR", "../uploads"),
        ("LOG_LEVEL", "VERBOSE"),
    ],
)
def test_config_console_rejects_unsafe_production_values(name, value):
    with pytest.raises(ConfigConsoleError):
        _validate(name, value)


@pytest.mark.parametrize(
    ("name", "value", "environment"),
    [
        ("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1", "production"),
        ("OPENROUTER_BASE_URL", "http://127.0.0.1:4010/v1", "local"),
        ("FRONTEND_URL", "https://oraone.in", "production"),
        ("FRONTEND_URL", "http://localhost:3000", "local"),
        ("CORS_ORIGINS", "https://oraone.in,https://www.oraone.in", "production"),
        ("TRUSTED_PROXY_IPS", "172.28.0.10", "production"),
        ("ALLOW_DEV_PASSWORD_LOGIN", "false", "production"),
        ("ALLOW_DEV_PASSWORD_LOGIN", "true", "local"),
        ("RATE_LIMIT_AUTH_PER_MINUTE", "10", "production"),
        ("SMTP_HOST", "smtp.example.test", "production"),
        ("REDIS_URL", "redis://redis:6379/0", "production"),
        ("REDIS_URL", "rediss://cache.example.test:6379/0", "production"),
        ("UPLOAD_DIR", "/var/lib/oraone/uploads", "production"),
        ("LOG_LEVEL", "INFO", "production"),
    ],
)
def test_config_console_accepts_safe_values(name, value, environment):
    assert _validate(name, value, environment) == value


def _production_env(**overrides: str) -> dict[str, str]:
    env = {
        "ENVIRONMENT": "production",
        "JWT_SECRET_KEY": "k7" * 20,
        "OPENROUTER_API_KEY": "sk-or-v1-" + "a" * 40,
        "RESEND_API_KEY": FAKE_RESEND,
        "RESEND_FROM": "OraOne <auth@oraone.in>",
        "LEGAL_TERMS_VERSION": "2026-12-01",
        "LEGAL_PRIVACY_VERSION": "2026-12-01",
        "LEGAL_MARKETING_VERSION": "2026-12-01",
        "INTEGRATIONS_ENCRYPTION_KEY": base64.urlsafe_b64encode(
            bytes([7]) * 32
        ).decode(),
    }
    env.update(overrides)
    return env


def test_startup_accepts_clean_production_env():
    assert find_configuration_problems(_production_env()) == []


def test_startup_rejects_plain_http_provider_base_url():
    problems = find_configuration_problems(
        _production_env(OPENROUTER_BASE_URL="http://127.0.0.1:4010/v1")
    )
    assert any("OPENROUTER_BASE_URL" in problem for problem in problems)


def test_startup_rejects_placeholder_optional_secrets():
    problems = find_configuration_problems(
        _production_env(SECRET_KEY="ci-only-secret", EMAIL_INBOUND_SECRET="change-me")
    )
    assert any("SECRET_KEY" in problem for problem in problems)
    assert any("EMAIL_INBOUND_SECRET" in problem for problem in problems)


def test_startup_rejects_sequential_test_fernet_key():
    sequential = base64.urlsafe_b64encode(bytes(range(32))).decode()
    problems = find_configuration_problems(
        _production_env(INTEGRATIONS_ENCRYPTION_KEY=sequential)
    )
    assert any("INTEGRATIONS_ENCRYPTION_KEY" in problem for problem in problems)


_SECRET_NAME = re.compile(r"(SECRET|TOKEN|PASSWORD|API_KEY|ENCRYPTION_KEY|_DSN)$")
_PLACEHOLDER = re.compile(
    r"(?i)(change-?me|placeholder|example|your-|ci-only|local-dev|dummy|"
    r"replace-me|not-a-secret|test-only|<[^>]*>|fill|random|sentinel|"
    r"never|unused|set-in|from-)"
)
_TEMPLATES = (
    REPO / ".env.example",
    REPO / ".env.production.example",
    BACKEND / ".env.example",
    BACKEND / ".env.production.example",
)


def test_env_templates_carry_no_real_secret_values():
    """The secret scanner allowlists the templates; this test is the guard.

    A secret-named template entry must be empty or visibly a placeholder,
    so pasting a real credential into a template fails the suite even
    though the scanner would skip the file.
    """
    offenders = []
    for template in _TEMPLATES:
        for line in template.read_text(encoding="utf-8").splitlines():
            match = re.match(r"#?([A-Z][A-Z0-9_]*)=(.*)$", line)
            if not match:
                continue
            name, value = match.group(1), match.group(2).strip()
            if not value:
                continue
            if name in {"DATABASE_URL", "ALEMBIC_DATABASE_URL", "REDIS_URL"}:
                # Credential-bearing URLs: the password segment must be a
                # visible placeholder, never a real password.
                if "@" in value and not (
                    _PLACEHOLDER.search(value) or ":password@" in value
                ):
                    offenders.append(f"{template.name}:{name}")
                continue
            if not _SECRET_NAME.search(name):
                continue
            if name in {"ALLOW_DEV_PASSWORD_LOGIN", "AI_MAX_OUTPUT_TOKENS"}:
                continue
            if name.endswith(("_CAP", "_TOKENS")) or "_TOKEN_" in name:
                continue
            if not _PLACEHOLDER.search(value):
                offenders.append(f"{template.name}:{name}")
    assert offenders == []
