"""Authentication service: email-code and dev password sign-in."""

from __future__ import annotations

import asyncio
import hmac
import os
import secrets
import uuid
from datetime import (
    datetime,
    timezone,
)
from fastapi import (
    HTTPException,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.log_redaction import redact_email
from app.core.security import (
    generate_numeric_code,
    hash_password,
    verify_password,
)
from app.database.models.signup_consent import SignupConsent
from app.database.models.user import User
from app.database.repositories.user_repository import UserRepository
from app.schemas.auth import (
    EmailCodeRequest,
    LoginRequest,
    TokensResponse,
    VerifyLoginOtpRequest,
)

from app.services.auth_service.common import (
    log,
    _LOGIN_CODE_TTL_SECONDS,
    RESEND_COOLDOWN_SECONDS,
    MAX_CODE_ATTEMPTS,
    MAX_CODE_SENDS,
    _LIMIT_WINDOW_SECONDS,
    _cache,
    _code_key,
    _hash_code,
    _consumed_digest_matches,
    _attempt_key,
    _send_key,
    _cooldown_key,
    _guard_cache,
    _guard_store,
    EmailDeliveryError,
)
from app.services.auth_service.sessions import (
    _issue_tokens,
    logout_all,
)


async def request_email_code(session: AsyncSession, data: EmailCodeRequest) -> None:
    """Start a passwordless sign-in by emailing a one-time code.

    The response is the same whatever the address is: the same work runs for
    an existing account, a new address and an inactive account (one read,
    one code, one stored digest, one email). Accounts are created when a
    correct code is entered, not when a code is requested, so a request
    never writes a row. Requests held back by the cooldown or the send
    limit are silent too.

    The one exception is delivery failure. That is an outage of the mail
    service, not of any account, so it is reported and the stored code
    removed.
    """
    from app.services.email_service import send_login_otp

    email = data.email.strip().lower()
    with _guard_store() as guard:
        # Cooldown: at most one code per address per RESEND_COOLDOWN_SECONDS.
        if not guard.set_if_not_exists(
            _cooldown_key(email), 1, ttl_seconds=RESEND_COOLDOWN_SECONDS
        ):
            log.info("email_code_cooldown")
            return
        sends = guard.increment(_send_key(email), ttl_seconds=_LIMIT_WINDOW_SECONDS)
    if sends > MAX_CODE_SENDS:
        log.info("email_code_send_limited")
        return

    # The same read for every address, so a request costs the same database
    # work whether or not an account exists.
    await UserRepository(session).get_by_email(email)

    code = generate_numeric_code()  # six digits from the OS CSPRNG
    pending = {
        "digest": _hash_code(email, code),
        "name": (data.name or "").strip()[:120] or None,
    }
    with _guard_store():
        _cache().set(_code_key(email), pending, ttl_seconds=_LOGIN_CODE_TTL_SECONDS)
    try:
        delivered = await asyncio.to_thread(send_login_otp, email, code=code)
    except Exception as exc:  # noqa: BLE001 - any sender failure means no code left
        log.error(
            "email_code_send_error email=%s err=%s",
            redact_email(email),
            type(exc).__name__,
        )
        delivered = False
    if not delivered:
        # Never report a code as issued when no email left the server. Clear
        # the code and the cooldown so the user can ask again straight away.
        with _guard_store():
            _cache().delete(_code_key(email))
            _guard_cache().delete(_cooldown_key(email))
        log.error("email_code_not_delivered email=%s", redact_email(email))
        raise EmailDeliveryError("sign-in code could not be delivered")
    log.info("email_code_sent email=%s", redact_email(email))


def _require_signup_acceptance(data: VerifyLoginOtpRequest) -> None:
    """Refuse account creation unless signup legal terms were accepted as shown.

    Runs after the code matched and before it is spent, so a missing tick
    box does not burn a valid code. The client must send the exact versions
    it displayed.
    """
    if settings.is_production and not settings.legal_versions_approved:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sign-up is temporarily unavailable. Please try again later.",
        )
    if not (data.terms_accepted and data.privacy_accepted):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Accept the Terms of Service and the Privacy Policy to create an account.",
        )
    if (
        data.terms_version != settings.legal_terms_version
        or data.privacy_version != settings.legal_privacy_version
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The legal documents have changed. Review them again and continue.",
        )


async def verify_email_code(
    session: AsyncSession,
    data: VerifyLoginOtpRequest,
    *,
    user_agent: str | None = None,
) -> TokensResponse:
    """Check the emailed code, then sign the address in.

    Every check counts as an attempt, reserved atomically before the code is
    compared. After ``MAX_CODE_ATTEMPTS`` attempts in a window the pending
    code is invalidated and further attempts are refused. A code is single
    use: it is spent with an atomic consume, so two concurrent requests
    with the right code cannot both sign in. A stored value that is not a
    digest record (for example a plain code written before this change)
    never matches.

    A new address gets its account here, in the same transaction as its
    signup consent records, and only after the required acceptances were
    sent as shown. Disabled accounts are refused and their live sessions
    revoked (Phase 1 behaviour; the caller already proved mailbox control
    with a correct code, so this reveals nothing to an enumerator).
    """
    email = data.email.strip().lower()
    with _guard_store() as guard:
        attempt = guard.increment(
            _attempt_key(email), ttl_seconds=_LIMIT_WINDOW_SECONDS
        )
        if attempt > MAX_CODE_ATTEMPTS:
            _cache().delete(_code_key(email))
            log.warning("email_code_locked email=%s", redact_email(email))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many incorrect attempts. Request a new code later.",
            )

        pending = _cache().get(_code_key(email))
        expected_digest = _hash_code(email, str(data.code))
        matched = isinstance(pending, dict) and hmac.compare_digest(
            str(pending.get("digest", "")), expected_digest
        )
        if not matched:
            if attempt >= MAX_CODE_ATTEMPTS:
                _cache().delete(_code_key(email))
            log.info("email_code_rejected attempt=%d", attempt)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incorrect or expired code.",
            )
        name = pending.get("name")

    users = UserRepository(session)
    user = await users.get_by_email(email)
    if user is None:
        _require_signup_acceptance(data)

    with _guard_store() as guard:
        # Atomic spend: only one request can take the pending code. The
        # consumed record must be the one whose digest matched above — a
        # code requested since then supersedes the verified one.
        consumed = _cache().consume(_code_key(email))
        if not _consumed_digest_matches(consumed, expected_digest):
            log.info("email_code_already_used")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incorrect or expired code.",
            )
        # The consumed record is authoritative for the signup name.
        name = consumed.get("name")
        guard.delete(_attempt_key(email))

    now = datetime.now(timezone.utc)
    if user is None:
        user = User(
            auth_subject=str(uuid.uuid4()),
            email=email,
            full_name=(name or email.split("@", 1)[0])[:120],
            password_hash=hash_password(secrets.token_urlsafe(48)),
            is_email_verified=True,
        )
        session.add(user)
        await session.flush()  # the consent rows need the new user id
        for document, version, granted in (
            ("terms", settings.legal_terms_version, True),
            ("privacy", settings.legal_privacy_version, True),
            (
                "marketing",
                settings.legal_marketing_version,
                bool(data.marketing_consent),
            ),
        ):
            session.add(
                SignupConsent(
                    user_id=user.id,
                    document=document,
                    version=version,
                    granted=granted,
                    recorded_at=now,
                )
            )
        log.info("signup_recorded user=%s", user.auth_subject)
    elif user.status.value != "active":
        # Disabled accounts cannot sign in, and any live sessions are cut.
        logout_all(user.auth_subject)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been disabled.",
        )
    user.is_email_verified = True
    user.last_login_at = now
    await session.commit()
    log.info("email_code_verified user=%s", user.auth_subject)
    return _issue_tokens(user, user_agent=user_agent)


async def dev_password_login(
    session: AsyncSession, data: LoginRequest, *, user_agent: str | None = None
) -> TokensResponse:
    """Sign in with a password, for local development only.

    Refused unless ``ENVIRONMENT=development`` and ``ALLOW_DEV_PASSWORD_LOGIN=true``.
    The endpoint responds with 404 in every other case, so it is not discoverable.
    """
    if not _dev_password_login_allowed():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")

    users = UserRepository(session)
    user = await users.get_by_email(data.email)
    if user is None or not verify_password(data.password, user.password_hash or ""):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if user.status.value != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been disabled.",
        )
    user.last_login_at = datetime.now(timezone.utc)
    await session.commit()
    log.warning("dev_password_login user=%s", user.auth_subject)
    return _issue_tokens(user, user_agent=user_agent)


def _dev_password_login_allowed() -> bool:
    """Development password sign-in is opt-in and never allowed in production."""
    return (
        settings.environment == "development"
        and settings.is_development
        and os.environ.get("ALLOW_DEV_PASSWORD_LOGIN", "false").strip().lower()
        == "true"
    )
