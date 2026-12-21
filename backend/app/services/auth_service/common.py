"""Authentication service: shared code, cache and guard helpers."""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from contextlib import contextmanager
from fastapi import (
    HTTPException,
    status,
)
from app.core.config import settings
from app.schemas.auth import TokensResponse
from app.services import token_service
from app.services.cache import get_shared_cache


log = logging.getLogger("app.auth.service")

#: How long an emailed sign-in code stays valid (5 minutes). Single use.
_LOGIN_CODE_TTL_SECONDS = 5 * 60

#: Minimum gap between two codes for the same address (resend cooldown).
RESEND_COOLDOWN_SECONDS = 60

_CODE_CACHE_NAMESPACE = "auth"

_GUARD_CACHE_NAMESPACE = "auth-guard"

#: Failed code checks allowed per email before the pending code is invalidated.
MAX_CODE_ATTEMPTS = 5

#: Sign-in codes that may be emailed to one address per window.
MAX_CODE_SENDS = 5

#: Fixed window for both counters above.
_LIMIT_WINDOW_SECONDS = 15 * 60

_AUTH_UNAVAILABLE = "Sign-in is temporarily unavailable. Please try again shortly."


def _cache():
    """Shared cache used for short-lived sign-in codes."""
    return get_shared_cache(_CODE_CACHE_NAMESPACE)


def _code_key(email: str) -> str:
    """Cache key for the pending sign-in code of ``email``."""
    return f"login_otp:{email.strip().lower()}"


def _hmac_digest(message: str) -> str:
    """HMAC-SHA256 of ``message`` keyed with the JWT signing secret."""
    if not settings.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY is required to hash sign-in codes")
    digest = hmac.new(
        settings.jwt_secret_key.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"hmac-sha256:{digest}"


def _hash_code(email: str, code: str) -> str:
    """Keyed digest of a sign-in code; only this is stored at rest.

    A 6-digit code has too little entropy for a plain hash (a leaked cache
    could be brute-forced offline), so the digest is HMAC-SHA256 keyed with
    the JWT signing secret and bound to the account email.
    """
    return _hmac_digest(f"{email.strip().lower()}:{code}")


def _hash_email_change_code(auth_subject: str, new_email: str, code: str) -> str:
    """Keyed digest of an email-change code, bound to account and new address.

    Binding both means a code issued for one account (or one target
    address) can never be replayed against another.
    """
    return _hmac_digest(
        f"email-change:{auth_subject}:{new_email.strip().lower()}:{code}"
    )


def _consumed_digest_matches(consumed, expected_digest: str) -> bool:
    """True only if the atomically consumed record is the one that matched.

    The pending record is read and compared, then spent later with an
    atomic consume. A newer code requested in between replaces the record,
    so the consume can return a different digest than the one verified.
    Authenticating then would accept a superseded code (and burn the new
    one); the consumed digest must be re-checked before proceeding.
    """
    return (
        isinstance(consumed, dict)
        and bool(expected_digest)
        and hmac.compare_digest(str(consumed.get("digest", "")), expected_digest)
    )


def _window_bucket() -> int:
    return int(time.time() // _LIMIT_WINDOW_SECONDS)


def _attempt_key(email: str) -> str:
    return f"otp_attempts:{email.strip().lower()}:{_window_bucket()}"


def _send_key(email: str) -> str:
    return f"otp_sends:{email.strip().lower()}:{_window_bucket()}"


def _cooldown_key(email: str) -> str:
    return f"otp_cooldown:{email.strip().lower()}"


def _guard_cache():
    return get_shared_cache(_GUARD_CACHE_NAMESPACE)


@contextmanager
def _guard_store():
    """Yield the shared store used for attempt and send counters.

    Fails closed: if the store cannot be reached, or production has no shared
    backend (the in-process fallback is per worker and cannot enforce limits
    across workers), the request is refused with a retryable 503.
    """
    try:
        cache = get_shared_cache(_GUARD_CACHE_NAMESPACE)
        if cache.name == "inprocess" and settings.is_production:
            raise RuntimeError("shared guard store required in production")
        yield cache
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - any store failure must fail closed
        log.error("auth_guard_store_unavailable err=%s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=_AUTH_UNAVAILABLE
        ) from exc


def _to_tokens_response(pair: token_service.TokenPair) -> TokensResponse:
    """Map an internal token pair to the public response schema."""
    return TokensResponse(
        access_token=pair.access_token,
        id_token=pair.access_token,  # single-token model; kept for API compatibility
        refresh_token=pair.refresh_token,
        token_type=pair.token_type,
        expires_in=pair.expires_in,
    )


class EmailDeliveryError(RuntimeError):
    """The sign-in code could not be delivered, so no code was issued."""
