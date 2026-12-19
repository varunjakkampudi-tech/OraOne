"""Centralized runtime configuration.

Authentication is self-hosted: users sign in with a one-time email code and
the API issues short-lived JWT access tokens plus a refresh token. Settings
are read once at import time and validated immediately, so a misconfigured
deployment fails at start-up instead of at the first request.

Fail-fast policy: required values raise at import time when missing or weak.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Always load backend/.env regardless of the working directory. Variables that
# are already set in the process environment take precedence over the file.
_BACKEND_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_BACKEND_ROOT / ".env", override=False)

#: The only ENVIRONMENT values that enable development behaviour. Every
#: other value -- unset, empty, unknown, ``staging``, ``prod`` -- is treated
#: as production (fail closed). This module is the single source of truth;
#: other modules must use ``settings.is_development`` /
#: ``settings.is_production`` (or the helpers below for an explicit mapping)
#: instead of reading ``ENVIRONMENT`` themselves.
#: Defined before the console-overrides load below: that load runs during
#: this module's import, before ``settings`` exists, and maps the process
#: to its override bucket with these helpers.
DEVELOPMENT_ENVIRONMENTS = frozenset({"development", "dev", "local", "test"})
_MIN_JWT_SECRET_LENGTH = 32


def normalize_environment(raw: str | None) -> str:
    """Canonical environment name; unset/empty means production."""
    return (raw or "").strip().lower() or "production"


def is_development_environment(raw: str | None) -> bool:
    """True only for an explicitly development-like ENVIRONMENT value."""
    return normalize_environment(raw) in DEVELOPMENT_ENVIRONMENTS


def is_production_environment(raw: str | None) -> bool:
    """True unless ENVIRONMENT is explicitly development-like.

    Staging counts as production-like, and so does any unknown value, so a
    typo can never silently enable development behaviour.
    """
    return not is_development_environment(raw)


# Values saved from the admin configuration console take effect at start-up,
# before the settings below are read. Failures never block start-up.
from app.core.config_overrides import (  # noqa: E402
    apply_stored_overrides_at_startup,
)

apply_stored_overrides_at_startup()


class Settings:
    """Typed view over environment variables used by the backend."""

    # Explicit override (tests); normally the live ENVIRONMENT value is used
    # so every consumer sees one canonical, fail-closed interpretation.
    _environment_override: str | None = None

    @property
    def environment(self) -> str:
        """Canonical ENVIRONMENT; unset/unknown values fail closed.

        Local work must set ENVIRONMENT=development (or dev/local/test)
        explicitly to enable development-only paths.
        """
        if self._environment_override is not None:
            return self._environment_override
        return normalize_environment(os.environ.get("ENVIRONMENT"))

    @environment.setter
    def environment(self, value: str | None) -> None:
        normalized = normalize_environment(value)
        # Setting the value the process environment already implies clears
        # any override, so test teardown cannot pin a stale environment.
        if normalized == normalize_environment(os.environ.get("ENVIRONMENT")):
            self._environment_override = None
        else:
            self._environment_override = normalized

    # Self-hosted authentication: Argon2 password hashes and HS256 JWTs.
    jwt_secret_key: str = os.environ.get("JWT_SECRET_KEY", "")
    jwt_access_ttl_minutes: int = int(os.environ.get("JWT_ACCESS_TTL_MINUTES", "15"))
    jwt_refresh_ttl_days: int = int(os.environ.get("JWT_REFRESH_TTL_DAYS", "30"))
    jwt_leeway_seconds: int = int(os.environ.get("JWT_LEEWAY_SECONDS", "60"))
    jwt_issuer_name: str = os.environ.get("JWT_ISSUER", "oraone-api")

    # Transactional email for sign-in codes (Resend, primary; SMTP fallback).
    # The key is server-side only: never sent to a browser, logged, or
    # returned by an API.
    resend_api_key: str = os.environ.get("RESEND_API_KEY", "").strip()
    resend_from: str = os.environ.get("RESEND_FROM", "OraOne <auth@oraone.in>").strip()

    # Optional Cloudflare Turnstile captcha (see app/services/turnstile.py).
    # Read live so console-saved overrides and tests see current values.
    # The secret is server-side only; the site key is public by design.
    @property
    def turnstile_site_key(self) -> str:
        return os.environ.get("TURNSTILE_SITE_KEY", "").strip()

    @property
    def turnstile_secret_key(self) -> str:
        return os.environ.get("TURNSTILE_SECRET_KEY", "").strip()

    # Legal document versions shown at signup. A version starting with
    # "draft" is not approved: production refuses to create accounts until
    # approved versions are set.
    legal_terms_version: str = os.environ.get(
        "LEGAL_TERMS_VERSION", "draft-2026-10-20"
    ).strip()
    legal_privacy_version: str = os.environ.get(
        "LEGAL_PRIVACY_VERSION", "draft-2026-10-20"
    ).strip()
    legal_marketing_version: str = os.environ.get(
        "LEGAL_MARKETING_VERSION", "draft-2026-10-20"
    ).strip()

    @property
    def legal_versions_approved(self) -> bool:
        """True only when all three signup documents have an approved version."""
        versions = (
            self.legal_terms_version,
            self.legal_privacy_version,
            self.legal_marketing_version,
        )
        return all(v and not v.lower().startswith("draft") for v in versions)

    def __init__(self) -> None:
        """Validate the security-critical settings before the app starts."""
        if len(self.jwt_secret_key) < _MIN_JWT_SECRET_LENGTH:
            raise RuntimeError(
                f"JWT_SECRET_KEY must be at least {_MIN_JWT_SECRET_LENGTH} characters. "
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )

    @property
    def is_development(self) -> bool:
        """True only for explicit development/dev/local/test environments."""
        return self.environment in DEVELOPMENT_ENVIRONMENTS

    @property
    def is_production(self) -> bool:
        """True for every non-development deployment (staging included).

        Development shortcuts are forbidden whenever this is true, which is
        the default when ENVIRONMENT is unset or unrecognised.
        """
        return not self.is_development

    @property
    def jwt_issuer(self) -> str:
        """The ``iss`` claim written into and required on every access token."""
        return self.jwt_issuer_name


settings = Settings()
