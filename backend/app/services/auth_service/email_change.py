"""Authentication service: email-address change."""

from __future__ import annotations

import asyncio
import hmac
from fastapi import (
    HTTPException,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.log_redaction import redact_email
from app.core.security import generate_numeric_code
from app.database.models.user import User
from app.database.repositories.user_repository import UserRepository

from app.services.auth_service.common import (
    log,
    _LOGIN_CODE_TTL_SECONDS,
    RESEND_COOLDOWN_SECONDS,
    MAX_CODE_ATTEMPTS,
    MAX_CODE_SENDS,
    _LIMIT_WINDOW_SECONDS,
    _cache,
    _hash_email_change_code,
    _consumed_digest_matches,
    _window_bucket,
    _guard_cache,
    _guard_store,
    EmailDeliveryError,
)
from app.services.auth_service.sessions import logout_all


def _email_change_key(auth_subject: str) -> str:
    return f"email_change:{auth_subject}"


def _email_change_attempt_key(auth_subject: str) -> str:
    return f"email_change_attempts:{auth_subject}:{_window_bucket()}"


def _email_change_send_key(auth_subject: str) -> str:
    return f"email_change_sends:{auth_subject}:{_window_bucket()}"


def _email_change_cooldown_key(auth_subject: str) -> str:
    return f"email_change_cooldown:{auth_subject}"


async def _require_active_user(session: AsyncSession, auth_subject: str) -> User:
    user = await UserRepository(session).get_by_auth_subject(auth_subject)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Account not found."
        )
    if user.status.value != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been disabled.",
        )
    return user


async def request_email_change(
    session: AsyncSession, *, auth_subject: str, new_email: str
) -> None:
    """Email a confirmation code to the requested new address.

    The caller is authenticated, so rate limits and the already-your-address
    case (the caller's own address, which reveals nothing about anyone
    else) are reported plainly. An address belonging to another account is
    refused silently: the response, the stored pending record, the email
    send and the cooldown/send accounting are exactly the same as for a
    usable address, so neither the result nor the timing reveals whether
    the address has an account. The code emailed in that case is not the
    code whose digest is stored, so it can never verify; the mailbox
    owner only learns that a change was requested, which the email itself
    already tells them to ignore if it was not them.
    """
    from app.services.email_service import send_email_change_otp

    user = await _require_active_user(session, auth_subject)
    new_email = new_email.strip().lower()

    with _guard_store() as guard:
        if not guard.set_if_not_exists(
            _email_change_cooldown_key(auth_subject),
            1,
            ttl_seconds=RESEND_COOLDOWN_SECONDS,
        ):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Please wait a minute before requesting another code.",
            )
        sends = guard.increment(
            _email_change_send_key(auth_subject), ttl_seconds=_LIMIT_WINDOW_SECONDS
        )
    if sends > MAX_CODE_SENDS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many codes requested. Please try again later.",
        )

    if new_email == user.email.strip().lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="That is already your account email address.",
        )
    existing = await UserRepository(session).get_by_email(new_email)
    usable = existing is None or existing.auth_subject == auth_subject
    if not usable:
        log.info("email_change_refused user=%s", auth_subject)

    code = generate_numeric_code()
    # For an unusable address the stored digest is for a different,
    # never-sent code: the pending record, the email and the response
    # are indistinguishable from the usable case, but verification can
    # never succeed — even if the address is freed in the meantime.
    pending_code = code
    while not usable and pending_code == code:
        pending_code = generate_numeric_code()
    pending = {
        "digest": _hash_email_change_code(auth_subject, new_email, pending_code),
        "new_email": new_email,
    }
    with _guard_store():
        _cache().set(
            _email_change_key(auth_subject),
            pending,
            ttl_seconds=_LOGIN_CODE_TTL_SECONDS,
        )
    try:
        delivered = await asyncio.to_thread(send_email_change_otp, new_email, code=code)
    except Exception as exc:  # noqa: BLE001 - any sender failure means no code left
        log.error(
            "email_change_send_error email=%s err=%s",
            redact_email(new_email),
            type(exc).__name__,
        )
        delivered = False
    if not delivered:
        with _guard_store():
            _cache().delete(_email_change_key(auth_subject))
            _guard_cache().delete(_email_change_cooldown_key(auth_subject))
        log.error("email_change_not_delivered email=%s", redact_email(new_email))
        raise EmailDeliveryError("email change code could not be delivered")
    log.info("email_change_code_sent user=%s", auth_subject)


async def verify_email_change(
    session: AsyncSession, *, auth_subject: str, code: str
) -> str:
    """Confirm the code, move the account to the new address, sign out everywhere.

    Returns the new email address. Every session (including the caller's)
    is revoked after the change commits, so the next sign-in must use the
    new address and prove mailbox control again.
    """
    from sqlalchemy.exc import IntegrityError

    from app.services.audit import audit

    user = await _require_active_user(session, auth_subject)

    with _guard_store() as guard:
        attempt = guard.increment(
            _email_change_attempt_key(auth_subject),
            ttl_seconds=_LIMIT_WINDOW_SECONDS,
        )
        if attempt > MAX_CODE_ATTEMPTS:
            _cache().delete(_email_change_key(auth_subject))
            log.warning("email_change_locked user=%s", auth_subject)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many incorrect attempts. Request a new code later.",
            )
        pending = _cache().get(_email_change_key(auth_subject))
        new_email = pending.get("new_email") if isinstance(pending, dict) else None
        expected_digest = (
            _hash_email_change_code(auth_subject, str(new_email), str(code))
            if new_email
            else ""
        )
        matched = (
            isinstance(pending, dict)
            and bool(new_email)
            and hmac.compare_digest(
                str(pending.get("digest", "")),
                expected_digest,
            )
        )
        if not matched:
            if attempt >= MAX_CODE_ATTEMPTS:
                _cache().delete(_email_change_key(auth_subject))
            log.info("email_change_rejected attempt=%d", attempt)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incorrect or expired code.",
            )

    # The address may have been claimed since the code was sent. Refuse
    # with the same response as a wrong code, so verification cannot be
    # used to confirm that an address belongs to another account.
    existing = await UserRepository(session).get_by_email(str(new_email))
    if existing is not None and existing.auth_subject != auth_subject:
        with _guard_store():
            _cache().delete(_email_change_key(auth_subject))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect or expired code.",
        )

    with _guard_store() as guard:
        # Atomic spend: only one request can take the pending code. The
        # consumed record must be the one whose digest matched above — a
        # code requested since then (possibly for another address)
        # supersedes the verified one.
        consumed = _cache().consume(_email_change_key(auth_subject))
        if not _consumed_digest_matches(consumed, expected_digest) or (
            str(consumed.get("new_email", "")).lower() != str(new_email).lower()
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incorrect or expired code.",
            )
        guard.delete(_email_change_attempt_key(auth_subject))

    user.email = str(new_email)
    user.is_email_verified = True
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect or expired code.",
        ) from exc

    logout_all(auth_subject)
    # Audit without either address: the event matters, the addresses are
    # personal data that does not belong in log lines.
    audit(
        "email_change",
        resource="user",
        organization_id="",
        user_id=str(user.id),
        resource_id=str(user.id),
        meta={"sessions_revoked": True},
    )
    log.info("email_changed user=%s", auth_subject)
    return str(new_email)
