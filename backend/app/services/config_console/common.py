"""Shared types, constants and helpers for the admin configuration console."""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from typing import Any, Optional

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


def _validate_value(value: str) -> str:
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
    return value.strip()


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
