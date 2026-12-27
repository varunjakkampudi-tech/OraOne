"""Optional Cloudflare Turnstile captcha verification.

Turnstile is off until the operator sets both ``TURNSTILE_SITE_KEY`` (public,
handed to the browser so it can render the widget) and
``TURNSTILE_SECRET_KEY`` (server-side only). With no secret configured,
:func:`verify_turnstile` is a no-op and the protected endpoints behave
exactly as before, so local development and deployments without a
Cloudflare account keep working.

Once a secret is set, verification fails closed: a missing token, a token
Cloudflare rejects, and an unreachable or malformed siteverify response all
refuse the request. The secret and the token are never logged.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

import httpx
from fastapi import HTTPException, status

from app.services.egress_guard import JSON_MAX_BYTES, provider_request_capped

log = logging.getLogger("app.turnstile")

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
_TIMEOUT_SECONDS = 10.0

#: Test seam, matching the voice TTS transport pattern: ``None`` means the
#: real network. Tests inject an ``httpx.MockTransport`` here.
_TRANSPORT: Optional[httpx.AsyncBaseTransport] = None


def site_key() -> str:
    """Public Turnstile site key, or ``""`` when not configured."""
    return os.environ.get("TURNSTILE_SITE_KEY", "").strip()


def _secret_key() -> str:
    return os.environ.get("TURNSTILE_SECRET_KEY", "").strip()


def captcha_config() -> dict:
    """Public captcha configuration for the browser.

    The widget is enabled only when both keys are present: a site key
    without a secret could render a widget nothing verifies, and a secret
    without a site key would refuse every request the browser cannot
    answer. The site key is only exposed when the widget is enabled.
    """
    enabled = bool(site_key() and _secret_key())
    return {"enabled": enabled, "site_key": site_key() if enabled else None}


async def _siteverify(secret: str, token: str) -> dict:
    """POST one token to Cloudflare siteverify and return the JSON body."""
    async with httpx.AsyncClient(
        timeout=_TIMEOUT_SECONDS, transport=_TRANSPORT
    ) as client:
        response = await provider_request_capped(
            client,
            "POST",
            SITEVERIFY_URL,
            max_bytes=JSON_MAX_BYTES,
            data={"secret": secret, "response": token},
        )
        response.raise_for_status()
        body = response.json()
    if not isinstance(body, dict):
        raise ValueError("siteverify returned a non-object body")
    return body


async def verify_turnstile(token: Optional[str]) -> None:
    """Verify a Turnstile token, or do nothing when Turnstile is off.

    Raises ``HTTPException`` 400 when a token is required but missing, and
    403 when Cloudflare rejects it or cannot be reached (fail closed: an
    unverifiable request is refused, never waved through).
    """
    secret = _secret_key()
    if not secret:
        return
    if not token or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Captcha verification is required. Please complete the captcha and try again.",
        )
    try:
        body = await _siteverify(secret, token.strip())
    except Exception as exc:  # noqa: BLE001 - any failure must fail closed
        # Exception type only: the request body carries the secret.
        log.warning("turnstile_siteverify_unavailable err=%s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Captcha verification could not be completed. Please try again.",
        ) from exc
    if body.get("success") is not True:
        codes = body.get("error-codes") or []
        log.info("turnstile_rejected codes=%s", ",".join(str(c) for c in codes)[:120])
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Captcha verification failed. Please try again.",
        )
