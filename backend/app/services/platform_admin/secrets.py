"""Masked, read-only secrets inventory (never plaintext)."""

from __future__ import annotations

import os
from typing import Any


# --------------------------------------------------------------------------- #
# Secrets (masked, read-only)                                                  #
# --------------------------------------------------------------------------- #
_SECRET_CATALOG: list[tuple[str, str, str]] = [
    # (env key, category, label)
    ("OPENROUTER_API_KEY", "ai", "OpenRouter / LLM API Key"),
    ("TWILIO_ACCOUNT_SID", "telephony", "Twilio Account SID"),
    ("TWILIO_AUTH_TOKEN", "telephony", "Twilio Auth Token"),
    ("TWILIO_API_KEY_SID", "telephony", "Twilio API Key SID"),
    ("TWILIO_API_KEY_SECRET", "telephony", "Twilio API Key Secret"),
    ("STRIPE_SECRET_KEY", "billing", "Stripe Secret Key"),
    ("STRIPE_WEBHOOK_SECRET", "billing", "Stripe Webhook Secret"),
    ("JWT_SECRET_KEY", "auth", "JWT Signing Secret"),
    ("GOOGLE_CLIENT_ID", "auth", "Google OAuth Client ID"),
    ("GOOGLE_CLIENT_SECRET", "auth", "Google OAuth Client Secret"),
    ("DATABASE_URL", "database", "Postgres Connection URL"),
    ("REDIS_URL", "cache", "Redis URL"),
    ("SMTP_HOST", "messaging", "SMTP Host"),
    ("SMTP_PASSWORD", "messaging", "SMTP Password"),
    ("ORAONE_BACKUP_STATUS_TOKEN", "operations", "Backup Status Recording Token"),
]


def _mask(value: str) -> str:
    if not value:
        return ""
    # Fail closed below 12 characters (the same floor as
    # ``app.core.config_registry.mask_secret``): a 4-character tail would
    # expose most of a short secret. Fixed width also hides its length.
    if len(value) < 12:
        return "•" * 8
    return "•" * 8 + value[-4:]


def secrets_inventory() -> dict[str, Any]:
    """Read-only, masked inventory of configured secrets.

    Editing/rotation is intentionally **not** exposed over the web API —
    plaintext secrets never leave the server. Only set/unset status and a
    masked value (at most a 4-char tail, and none for short values) are
    returned. The exact length is not returned either: it narrows a
    brute-force search and has no operational use.
    """
    items = []
    for key, category, label in _SECRET_CATALOG:
        raw = os.environ.get(key, "")
        items.append(
            {
                "key": key,
                "label": label,
                "category": category,
                "is_set": bool(raw),
                "masked": _mask(raw) if raw else None,
            }
        )
    return {
        "items": items,
        "editable": False,
        "note": "Secrets are read-only here. Rotate them through your secrets manager / deploy pipeline; plaintext is never returned.",
    }
