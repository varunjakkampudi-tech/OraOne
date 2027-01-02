"""Fail-fast configuration checks for production-like deployments.

Runs once at application startup (called from the server lifespan). In every
non-development environment (unset/unknown ENVIRONMENT included -- see
:mod:`app.core.config`) it refuses to boot when an enabled provider is
missing a secret it cannot operate or verify webhooks without, when no mail
provider is configured (sign-in is passwordless, so mail is mandatory), or
when no dedicated integrations encryption key is set. Explicit local
development/test environments are never blocked.

Error messages list only setting NAMES and the reason a setting is wrong.
Values are never included, so the output is safe to put in logs.
"""

from __future__ import annotations

import base64
import os
from collections.abc import Mapping

from app.core.config import is_production_environment

MIN_JWT_SECRET_LENGTH = 32

#: Substrings that mark a value as an example/dummy placeholder. Production
#: must never boot on placeholder secrets (the repo and its .env.example are
#: public); development/test may use dummy values freely because these
#: checks are only enforced in production-like environments.
_PLACEHOLDER_MARKERS = (
    "change-me",
    "changeme",
    "placeholder",
    "example",
    "test-only",
    "not-a-secret",
    "dummy",
    "replace-me",
    "your-",
    "xxxx",
    "todo",
    "ci-only",
    "local-dev",
    "dev-secret",
)


def _is_placeholder(value: str) -> bool:
    lowered = value.strip().lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


class StartupConfigurationError(RuntimeError):
    """Raised when a production-like deployment is missing required settings."""


def _value(env: Mapping[str, str], name: str) -> str:
    return (env.get(name) or "").strip()


def is_production_like(env: Mapping[str, str] | None = None) -> bool:
    """Fail closed: only explicit development values are not production-like."""
    source = os.environ if env is None else env
    return is_production_environment(source.get("ENVIRONMENT"))


def find_configuration_problems(env: Mapping[str, str] | None = None) -> list[str]:
    """Return ``NAME (reason)`` entries for every missing or invalid setting.

    The rules apply regardless of environment; callers decide whether to
    enforce them (see :func:`validate_startup_configuration`).
    """
    source = os.environ if env is None else env
    problems: list[str] = []

    def add(entry: str) -> None:
        if entry not in problems:
            problems.append(entry)

    # Local access tokens are signed with this key; a short key is forgeable.
    if len(_value(source, "JWT_SECRET_KEY")) < MIN_JWT_SECRET_LENGTH:
        add("JWT_SECRET_KEY (missing or shorter than 32 characters)")
    elif _is_placeholder(_value(source, "JWT_SECRET_KEY")):
        add("JWT_SECRET_KEY (placeholder value; set a real secret)")

    # Twilio: any TWILIO_* setting being present means the integration is in use.
    # REST calls may authenticate with an API key pair, but webhook
    # signatures (inbound messages, voice, call status) are HMACs computed
    # with the account auth token only, so TWILIO_AUTH_TOKEN stays required
    # even when an API key is configured -- an API-key-only deployment
    # would refuse every webhook and never settle a call.
    twilio_in_use = any(
        name.startswith("TWILIO_") and _value(source, name) for name in source
    )
    if twilio_in_use:
        if not _value(source, "TWILIO_ACCOUNT_SID"):
            add("TWILIO_ACCOUNT_SID")
        if not _value(source, "TWILIO_AUTH_TOKEN"):
            add(
                "TWILIO_AUTH_TOKEN (required to verify Twilio webhook "
                "signatures; an API key cannot verify them)"
            )
        # The API key pair is all-or-nothing: half a pair would silently
        # fall back to auth-token REST auth instead of the intended key.
        api_key_sid = _value(source, "TWILIO_API_KEY_SID")
        api_key_secret = _value(source, "TWILIO_API_KEY_SECRET")
        if bool(api_key_sid) != bool(api_key_secret):
            missing_half = (
                "TWILIO_API_KEY_SECRET" if api_key_sid else "TWILIO_API_KEY_SID"
            )
            add(f"{missing_half} (required with its API key pair; set both or neither)")
        # Twilio signs the exact public URL, so it must be configured and https.
        public_base = _value(source, "PUBLIC_API_BASE_URL")
        if not public_base:
            add("PUBLIC_API_BASE_URL (required when Twilio is configured)")
        elif not public_base.lower().startswith("https://"):
            add(
                "PUBLIC_API_BASE_URL (must be an https:// URL when Twilio is configured)"
            )

    # Meta: webhook signatures for WhatsApp and Instagram share one app secret.
    if _value(source, "META_WHATSAPP_ACCESS_TOKEN") or _value(
        source, "META_INSTAGRAM_ACCESS_TOKEN"
    ):
        if not _value(source, "META_WHATSAPP_APP_SECRET"):
            add("META_WHATSAPP_APP_SECRET (required when a Meta access token is set)")

    # AI replies need a model provider key.
    if not _value(source, "OPENROUTER_API_KEY"):
        add("OPENROUTER_API_KEY (required for AI replies)")
    elif _is_placeholder(_value(source, "OPENROUTER_API_KEY")):
        add("OPENROUTER_API_KEY (placeholder value; set a real key)")

    # The provider API key is sent to this base URL, so a production-like
    # deployment must never point it at a plain-HTTP endpoint. Empty keeps
    # the built-in https default; local stubs run in development only.
    openrouter_base = _value(source, "OPENROUTER_BASE_URL")
    if openrouter_base and not openrouter_base.lower().startswith("https://"):
        add("OPENROUTER_BASE_URL (must be an https:// URL in production)")

    # Operator alert paging: optional, but a configured webhook must be
    # an https URL with a host. The URL may carry a secret in its path,
    # so problems name the setting only, never the value. Interval and
    # cooldown overrides must be whole seconds in their sane ranges;
    # the runtime clamps as a second line of defence.
    operator_webhook = _value(source, "ORAONE_OPERATOR_ALERT_WEBHOOK_URL")
    if operator_webhook:
        if _is_placeholder(operator_webhook):
            add(
                "ORAONE_OPERATOR_ALERT_WEBHOOK_URL (placeholder value; "
                "set a real webhook URL or leave unset)"
            )
        elif not operator_webhook.lower().startswith("https://"):
            add(
                "ORAONE_OPERATOR_ALERT_WEBHOOK_URL (must be an https:// "
                "URL in production)"
            )
        elif len(operator_webhook) <= len("https://") or " " in operator_webhook:
            add("ORAONE_OPERATOR_ALERT_WEBHOOK_URL (must be a valid https URL)")
    # Latency threshold: 0 disables latency alerting; any other value
    # must be whole milliseconds in the sane range.
    latency_raw = _value(source, "ORAONE_LATENCY_ALERT_THRESHOLD_MS")
    if latency_raw:
        try:
            latency_ms = int(latency_raw)
        except ValueError:
            latency_ms = -1
        if latency_ms != 0 and not 50 <= latency_ms <= 60000:
            add(
                "ORAONE_LATENCY_ALERT_THRESHOLD_MS (must be 0 to disable, "
                "or whole milliseconds between 50 and 60000)"
            )
    for name, low, high in (
        ("ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS", 60, 3600),
        ("ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS", 60, 86400),
    ):
        raw = _value(source, name)
        if raw:
            try:
                seconds = int(raw)
            except ValueError:
                seconds = -1
            if not low <= seconds <= high:
                add(f"{name} (must be whole seconds between {low} and {high})")

    # Optional signing/inbound secrets: when set, they must not be the
    # public placeholder values from the templates or CI fixtures.
    for optional_secret in ("SECRET_KEY", "EMAIL_INBOUND_SECRET"):
        if _is_placeholder(_value(source, optional_secret)):
            add(f"{optional_secret} (placeholder value; set a real secret)")

    # Sign-up and sign-in codes are delivered through Resend in production.
    # SMTP remains a development/CI fallback only, so a production deploy
    # without Resend must fail closed instead of silently losing codes.
    if not _value(source, "RESEND_API_KEY"):
        add("RESEND_API_KEY (required in production for sign-up/sign-in codes)")
    elif _is_placeholder(_value(source, "RESEND_API_KEY")):
        add("RESEND_API_KEY (placeholder value; set a real key)")
    resend_from = _value(source, "RESEND_FROM") or "OraOne <auth@oraone.in>"
    if "@oraone.in" not in resend_from.lower():
        add("RESEND_FROM (must send from the verified oraone.in domain)")

    # Published legal versions gate account creation; production must not
    # boot with draft versions while the site invites sign-ups.
    for name in (
        "LEGAL_TERMS_VERSION",
        "LEGAL_PRIVACY_VERSION",
        "LEGAL_MARKETING_VERSION",
    ):
        value = _value(source, name)
        if not value or value.lower().startswith("draft"):
            add(f"{name} (must be a published, non-draft version)")

    # Integration secrets must use a dedicated encryption key in production.
    # Deriving one from the JWT/secret key (the local-development fallback in
    # app.core.crypto) reuses signing material for encryption and is refused.
    encryption_key = _value(source, "INTEGRATIONS_ENCRYPTION_KEY")
    if not encryption_key:
        add(
            "INTEGRATIONS_ENCRYPTION_KEY (required in production; "
            "JWT-derived fallback is not allowed)"
        )
    else:
        try:
            decoded = base64.urlsafe_b64decode(encryption_key.encode("ascii"))
        except Exception:  # noqa: BLE001 - any malformed key is one problem
            decoded = b""
        if decoded == bytes(32) or decoded == bytes(range(32)):
            # All-zero and the sequential 0..31 test-fixture key are both
            # public values; either would make stored secrets decryptable
            # by anyone who has seen the repository.
            add(
                "INTEGRATIONS_ENCRYPTION_KEY (placeholder test key; "
                "generate a real Fernet key)"
            )
        elif len(decoded) != 32:
            add(
                "INTEGRATIONS_ENCRYPTION_KEY (must be a urlsafe-base64 "
                "32-byte Fernet key)"
            )

    # Capacity guard: API workers x per-process pool (plus the background
    # worker and migration job) must stay inside a safe share of Postgres
    # max_connections. Oversizing only shows up under load as refused
    # connections, so refuse it at boot instead (app.services.capacity).
    from app.services.capacity import capacity_problems

    for problem in capacity_problems(source):
        add(problem)

    return problems


def validate_startup_configuration(env: Mapping[str, str] | None = None) -> None:
    """Raise :class:`StartupConfigurationError` in production-like environments.

    Does nothing in explicit development/test environments, so local runs
    need no provider secrets. Unset/unknown ENVIRONMENT is production-like.
    """
    source = os.environ if env is None else env
    if not is_production_like(source):
        return
    problems = find_configuration_problems(source)
    if problems:
        raise StartupConfigurationError(
            "Refusing to start: incomplete configuration for a production-like "
            "environment. Missing or invalid settings (values not shown): "
            + "; ".join(problems)
        )
