"""Shared types, constants and helpers for the admin configuration console."""

from __future__ import annotations

import ipaddress
import logging
import re
import uuid
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlsplit

from app.core.config_registry import ConfigKey, mask_secret
from app.core.crypto import decrypt

log = logging.getLogger("app.config_console")

AUDIT_RESOURCE = "admin_config"
PLATFORM_ORG = "platform"
MAX_VALUE_LENGTH = 2048
MIN_REASON_LENGTH = 10
MAX_REASON_LENGTH = 500
HISTORY_LIMIT = 50
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


class ConfigConsoleError(Exception):
    """A request the console refuses. ``status`` is the HTTP status to return."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class AuditContext:
    actor_id: str
    actor_email: str
    ip: Optional[str] = None
    request_id: Optional[str] = None


def current_environment() -> str:
    """Console bucket for this process, fail-closed via canonical settings.

    Only explicit development environments are ``local``; unset/unknown
    ENVIRONMENT is ``production`` (plain values are then never returned).
    """
    from app.core.config import settings

    return "local" if settings.is_development else "production"


def _decrypt_value(encrypted: Optional[str]) -> Optional[str]:
    """Return the stored plaintext, or None when it cannot be read (no key, wrong key)."""
    if not encrypted:
        return None
    try:
        return decrypt(encrypted)
    except RuntimeError:
        # The encryption key is not configured on this server.
        return None


def _uuid_or_none(value: str) -> Any:
    try:
        return uuid.UUID(value)
    except (TypeError, ValueError):
        return None


# Per-key shape checks. The console can retarget credential-bearing
# endpoints (provider base URL, SMTP host, Redis, tracing) and security
# boundaries (CORS origins, trusted proxies, enforcement switches), so a
# draft value must at least be the right shape for its key: a typo or a
# hostile value must not silently redirect secrets to a plain-HTTP or
# private endpoint, widen credentialed CORS, or disable a limit by
# setting it to an absurd number. Production-bucket values are stricter
# than local ones (HTTPS, no loopback/private literal hosts).
_URL_KEYS = frozenset(
    {
        "FRONTEND_URL",
        "APP_URL",
        "BACKEND_PUBLIC_URL",
        "PUBLIC_BACKEND_URL",
        "BACKEND_URL",
        "PUBLIC_API_BASE_URL",
        "WIDGET_API_BASE",
        "WIDGET_CDN_BASE",
        "OPENROUTER_BASE_URL",
        "OPENROUTER_SITE_URL",
        "GOOGLE_REDIRECT_URI",
        "OTEL_EXPORTER_OTLP_ENDPOINT",
    }
)
_BOOL_KEYS = frozenset(
    {
        "ALLOW_DEV_PASSWORD_LOGIN",
        "ORAONE_FREE_ACCESS_ONLY",
        "AUTHZ_ENFORCE_SUBSCRIPTION",
        "AUTHZ_ENFORCE_QUOTAS",
        "SMTP_USE_SSL",
        "SMTP_USE_STARTTLS",
    }
)
# name -> (minimum, maximum) for integer-valued keys.
_INT_BOUNDS: dict[str, tuple[int, int]] = {
    "JWT_ACCESS_TTL_MINUTES": (1, 1440),
    "JWT_REFRESH_TTL_DAYS": (1, 365),
    "JWT_LEEWAY_SECONDS": (0, 600),
    "SMTP_PORT": (1, 65535),
    "OPENROUTER_TIMEOUT": (1, 600),
    "EMBEDDING_TIMEOUT": (1, 600),
    "AI_MAX_OUTPUT_TOKENS": (1, 200_000),
    "WIDGET_SESSION_TTL_DAYS": (1, 365),
    "CONVERSATION_SHARE_TTL_DAYS": (1, 365),
}
_INT_SUFFIX_BOUNDS: tuple[tuple[str, tuple[int, int]], ...] = (
    ("_PER_MINUTE", (1, 100_000)),
    ("_PER_MIN", (1, 100_000)),
    ("_PER_15_MINUTES", (1, 100_000)),
    ("_CAP", (0, 1_000_000_000)),
    ("_TOKENS", (0, 1_000_000_000)),
    ("_CALLS", (0, 1_000_000)),
)
_FLOAT_KEYS = frozenset({"AI_DAILY_USD_CAP", "AI_MONTHLY_USD_CAP"})
_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)


def _invalid(name: str, message: str) -> ConfigConsoleError:
    return ConfigConsoleError(400, f"{name}: {message}")


def _is_private_or_loopback_host(host: str) -> bool:
    if host in {"localhost"} or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return not address.is_global


def _validate_url_value(name: str, value: str, *, production: bool) -> None:
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise _invalid(name, "value must be an http(s) URL with a host.")
    if parts.username or parts.password:
        raise _invalid(name, "URL must not contain embedded credentials.")
    try:
        parts.port
    except ValueError:
        raise _invalid(name, "URL contains an invalid port.") from None
    if production:
        if parts.scheme != "https":
            raise _invalid(name, "production value must use https.")
        if _is_private_or_loopback_host(parts.hostname):
            raise _invalid(
                name, "production value must not point at a private or loopback host."
            )
    if name == "OPENROUTER_BASE_URL" and production:
        # The provider API key is sent to this host. In production it may
        # only ever be the provider itself, never an arbitrary endpoint
        # that would receive the stored key.
        host = parts.hostname.lower()
        if host != "openrouter.ai" and not host.endswith(".openrouter.ai"):
            raise _invalid(name, "production value must be an openrouter.ai endpoint.")


def _validate_key_shape(name: str, value: str, environment: str) -> None:
    production = environment == "production"
    if name in _URL_KEYS:
        _validate_url_value(name, value, production=production)
    elif name == "CORS_ORIGINS":
        for origin in value.split(","):
            origin = origin.strip()
            parts = urlsplit(origin)
            if (
                not origin
                or origin == "*"
                or parts.scheme not in {"http", "https"}
                or not parts.hostname
                or parts.username
                or parts.password
                or parts.path not in {"", "/"}
                or parts.query
                or parts.fragment
            ):
                raise _invalid(
                    name, "value must list exact http(s) origins, never a wildcard."
                )
            if production and parts.scheme != "https":
                raise _invalid(name, "production origins must use https.")
    elif name == "TRUSTED_PROXY_IPS":
        for entry in value.split(","):
            entry = entry.strip()
            try:
                network = ipaddress.ip_network(entry, strict=False)
            except ValueError:
                raise _invalid(
                    name, "value must list IP addresses or CIDR networks."
                ) from None
            if network.prefixlen == 0:
                raise _invalid(name, "trusting every proxy would defeat rate limiting.")
    elif name in _BOOL_KEYS:
        if value.lower() not in {"true", "false"}:
            raise _invalid(name, "value must be true or false.")
        if (
            name == "ALLOW_DEV_PASSWORD_LOGIN"
            and production
            and value.lower() == "true"
        ):
            raise _invalid(
                name, "development password sign-in can never be enabled in production."
            )
    elif name in _FLOAT_KEYS:
        try:
            number = float(value)
        except ValueError:
            raise _invalid(name, "value must be a number.") from None
        if not 0 <= number <= 1_000_000:
            raise _invalid(name, "value is outside the allowed range.")
    elif name == "SMTP_HOST":
        if not _HOSTNAME_RE.match(value):
            raise _invalid(name, "value must be a plain hostname.")
    elif name == "REDIS_URL":
        parts = urlsplit(value)
        if parts.scheme not in {"redis", "rediss"} or not parts.hostname:
            raise _invalid(name, "value must be a redis:// or rediss:// URL.")
        if (
            production
            and parts.scheme != "rediss"
            and "." in parts.hostname
            and not _is_private_or_loopback_host(parts.hostname)
        ):
            raise _invalid(
                name, "a public Redis host must use rediss:// (TLS) in production."
            )
    elif name == "UPLOAD_DIR":
        if not value.startswith("/") or ".." in value.split("/"):
            raise _invalid(name, "value must be an absolute path without '..'.")
    elif name == "LOG_LEVEL":
        if value.upper() not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise _invalid(name, "value must be a standard log level.")
    else:
        bounds = _INT_BOUNDS.get(name)
        if bounds is None:
            for suffix, suffix_bounds in _INT_SUFFIX_BOUNDS:
                if name.endswith(suffix):
                    bounds = suffix_bounds
                    break
        if bounds is not None:
            try:
                number = int(value)
            except ValueError:
                raise _invalid(name, "value must be a whole number.") from None
            if not bounds[0] <= number <= bounds[1]:
                raise _invalid(
                    name, f"value must be between {bounds[0]} and {bounds[1]}."
                )


def _validate_value(
    value: str, *, key: Optional[ConfigKey] = None, environment: str = "production"
) -> str:
    if not isinstance(value, str):
        raise ConfigConsoleError(400, "Value must be text.")
    if len(value) > MAX_VALUE_LENGTH:
        raise ConfigConsoleError(
            400, f"Value must be {MAX_VALUE_LENGTH} characters or fewer."
        )
    if _CONTROL_CHARS.search(value):
        raise ConfigConsoleError(
            400, "Value must not contain line breaks or control characters."
        )
    if not value.strip():
        raise ConfigConsoleError(
            400, "Value is empty. Send null to mark the saved value for removal."
        )
    clean = value.strip()
    if key is not None:
        _validate_key_shape(key.name, clean, environment)
    return clean


def _describe(
    key: ConfigKey, stored: Optional[str], environment: str
) -> dict[str, Any]:
    """Masked view of one value. Secrets show a tail; plain values only for local."""
    is_set = bool(stored)
    if key.kind == "secret":
        return {
            "is_set": is_set,
            "masked_tail": mask_secret(stored) if is_set else None,
            "value": None,
        }
    return {
        "is_set": is_set,
        "masked_tail": None,
        "value": stored if (is_set and environment == "local") else None,
    }
