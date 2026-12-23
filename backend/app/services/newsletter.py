"""Newsletter double opt-in.

Subscribing never makes an address a subscriber on its own. A subscribe
request records the address as ``pending`` and emails it a confirmation
link; only opening that link (``POST``/``GET /api/newsletter/confirm``)
moves the row to ``confirmed``, and only ``confirmed`` rows may be treated
as subscribed. ``POST``/``GET /api/newsletter/unsubscribe`` moves a row to
``unsubscribed``.

Tokens are high-entropy random values; only their SHA-256 hashes are
stored, so a database read never yields a usable link. The confirmation
token expires after :data:`CONFIRM_TOKEN_TTL`, is single-use (cleared on
confirm, on unsubscribe, and when a fresh subscribe request rotates it),
and an expired or already-used link is refused. The unsubscribe token
stays valid for the current subscription cycle so the link in the
confirmation email keeps working after confirming; a new subscribe cycle
rotates it, which retires links from earlier cycles.

Honesty rules:

- The subscribe response is identical whether the address is new, already
  pending, or already confirmed, and it never claims the address is
  subscribed: confirmation is still required.
- When no mail provider is configured, no public base URL is configured
  for the links, or the provider refuses the confirmation email, the
  request fails with 503 instead of claiming a confirmation email is on
  its way. Nothing is reported as sent unless the provider accepted it
  (``email_service.send_email`` returns ``True``).
- Captcha is the route's job (``app.services.turnstile``): with no
  Turnstile secret configured it is explicitly off and the response makes
  no claim of captcha verification; once a secret is configured,
  verification fails closed (missing/invalid token or unreachable
  siteverify refuses the request before anything is stored or emailed).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.contact import NewsletterSubscriber
from app.services import email_service

log = logging.getLogger("app.newsletter")

STATUS_PENDING = "pending"
STATUS_CONFIRMED = "confirmed"
STATUS_UNSUBSCRIBED = "unsubscribed"

#: How long a confirmation link stays valid.
CONFIRM_TOKEN_TTL = timedelta(hours=48)

_PENDING_MESSAGE = (
    "If this address is not already subscribed, a confirmation email is "
    "on its way. Please open the confirmation link within 48 hours to "
    "complete your subscription."
)
_SEND_FAILED_DETAIL = (
    "We could not send the confirmation email. Please try again later."
)
_CONFIRM_INVALID_DETAIL = (
    "This confirmation link is invalid or has expired. Please subscribe "
    "again to receive a new confirmation email."
)
_UNSUBSCRIBE_INVALID_DETAIL = "This unsubscribe link is invalid."


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public_base_url() -> str:
    """Public origin the confirmation/unsubscribe links point at.

    The links target this API (``/api/newsletter/...``), so a configured
    public backend origin wins; otherwise the public web origin is used,
    which reaches the API through the same-domain ``/api`` proxy. Empty
    when nothing is configured, in which case no usable link exists and
    subscribing fails closed rather than emailing a dead link.
    """
    for name in ("BACKEND_PUBLIC_URL", "PUBLIC_BACKEND_URL", "FRONTEND_URL", "APP_URL"):
        value = os.environ.get(name, "").strip().rstrip("/")
        if value:
            return value
    return ""


def _start_pending_cycle(row: NewsletterSubscriber, now: datetime) -> tuple[str, str]:
    """Put ``row`` into a fresh pending cycle; return the raw tokens.

    Rotating both tokens retires every link from any earlier cycle.
    ``confirmed_at`` is cleared so a pending row never looks confirmed;
    ``status`` is the authoritative field either way.
    """
    confirm_token = secrets.token_urlsafe(32)
    unsubscribe_token = secrets.token_urlsafe(32)
    row.status = STATUS_PENDING
    row.confirmed_at = None
    row.unsubscribed_at = None
    row.confirm_token_hash = _hash_token(confirm_token)
    row.confirm_token_expires_at = now + CONFIRM_TOKEN_TTL
    row.unsubscribe_token_hash = _hash_token(unsubscribe_token)
    return confirm_token, unsubscribe_token


async def _by_email(
    session: AsyncSession, email: str
) -> Optional[NewsletterSubscriber]:
    return await session.scalar(
        select(NewsletterSubscriber).where(NewsletterSubscriber.email == email)
    )


async def _send_confirmation_email(
    row: NewsletterSubscriber,
    *,
    base_url: str,
    confirm_token: str,
    unsubscribe_token: str,
) -> bool:
    confirm_url = (
        f"{base_url}/api/newsletter/confirm?token={quote(confirm_token, safe='')}"
    )
    unsubscribe_url = (
        f"{base_url}/api/newsletter/unsubscribe"
        f"?token={quote(unsubscribe_token, safe='')}"
    )
    try:
        return await asyncio.to_thread(
            email_service.send_email,
            to=row.email,
            subject="Confirm your OraOne newsletter subscription",
            template="newsletter_confirm.html",
            preheader="Confirm your subscription to complete sign-up.",
            context={
                "confirm_url": confirm_url,
                "unsubscribe_url": unsubscribe_url,
                "expires_in": "48 hours",
            },
            idempotency_key=(
                f"newsletter-confirm:{row.id}:{(row.confirm_token_hash or '')[:16]}"
            ),
        )
    except Exception as exc:  # noqa: BLE001 - report as not sent, never claim sent
        log.warning("newsletter_confirmation_send_failed err=%s", type(exc).__name__)
        return False


async def request_subscription(session: AsyncSession, email: str) -> dict:
    """Record a pending subscription and email the confirmation link.

    Returns the generic pending response (see module docstring). Raises
    503 when the confirmation email cannot be sent; a pending row left
    behind by a provider refusal is harmless because it is not treated
    as subscribed and a retry rotates the token and resends.
    """
    base_url = _public_base_url()
    if not base_url or not email_service.delivery_configured():
        # Checked before any lookup so the refusal reveals nothing about
        # whether the address is already subscribed.
        log.warning(
            "newsletter_subscribe_unavailable base_url_configured=%s "
            "mail_configured=%s",
            bool(base_url),
            email_service.delivery_configured(),
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_SEND_FAILED_DETAIL,
        )

    now = datetime.now(timezone.utc)
    row = await _by_email(session, email)
    if row is not None and row.status == STATUS_CONFIRMED:
        # Already subscribed: no state change, no email, and the same
        # response as everyone else so subscription status is not leaked.
        return {"status": "pending_confirmation", "message": _PENDING_MESSAGE}

    if row is None:
        row = NewsletterSubscriber(email=email)
        confirm_token, unsubscribe_token = _start_pending_cycle(row, now)
        session.add(row)
        try:
            await session.commit()
        except IntegrityError:
            # A concurrent subscribe for the same address won the insert;
            # fall through to the existing-row path with that row.
            await session.rollback()
            row = await _by_email(session, email)
            if row is None:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=_SEND_FAILED_DETAIL,
                ) from None
            if row.status == STATUS_CONFIRMED:
                return {
                    "status": "pending_confirmation",
                    "message": _PENDING_MESSAGE,
                }
            confirm_token, unsubscribe_token = _start_pending_cycle(row, now)
            await session.commit()
    else:
        # Pending or previously unsubscribed: fresh cycle, fresh links.
        confirm_token, unsubscribe_token = _start_pending_cycle(row, now)
        await session.commit()

    sent = await _send_confirmation_email(
        row,
        base_url=base_url,
        confirm_token=confirm_token,
        unsubscribe_token=unsubscribe_token,
    )
    if not sent:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_SEND_FAILED_DETAIL,
        )
    return {"status": "pending_confirmation", "message": _PENDING_MESSAGE}


def _is_expired(expires_at: Optional[datetime], now: datetime) -> bool:
    if expires_at is None:
        return True
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at <= now


async def confirm_subscription(session: AsyncSession, token: str) -> dict:
    """Confirm a pending subscription from its emailed token (single-use)."""
    row = None
    if token and token.strip():
        row = await session.scalar(
            select(NewsletterSubscriber).where(
                NewsletterSubscriber.confirm_token_hash == _hash_token(token.strip())
            )
        )
    now = datetime.now(timezone.utc)
    if row is None or row.status != STATUS_PENDING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_CONFIRM_INVALID_DETAIL,
        )
    if _is_expired(row.confirm_token_expires_at, now):
        # Retire the dead link; the address stays pending, not subscribed,
        # until a fresh subscribe request issues a new link.
        row.confirm_token_hash = None
        row.confirm_token_expires_at = None
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_CONFIRM_INVALID_DETAIL,
        )
    row.status = STATUS_CONFIRMED
    row.confirmed_at = now
    row.unsubscribed_at = None
    # Single-use: the same link can never confirm again.
    row.confirm_token_hash = None
    row.confirm_token_expires_at = None
    await session.commit()
    return {
        "status": STATUS_CONFIRMED,
        "message": "Your subscription is confirmed.",
    }


async def unsubscribe(session: AsyncSession, token: str) -> dict:
    """Unsubscribe the address that owns ``token``. Idempotent per cycle."""
    row = None
    if token and token.strip():
        row = await session.scalar(
            select(NewsletterSubscriber).where(
                NewsletterSubscriber.unsubscribe_token_hash
                == _hash_token(token.strip())
            )
        )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_UNSUBSCRIBE_INVALID_DETAIL,
        )
    if row.status != STATUS_UNSUBSCRIBED:
        row.status = STATUS_UNSUBSCRIBED
        row.unsubscribed_at = datetime.now(timezone.utc)
        # A pending confirmation link must not resurrect the subscription.
        row.confirm_token_hash = None
        row.confirm_token_expires_at = None
        await session.commit()
    return {
        "status": STATUS_UNSUBSCRIBED,
        "message": "You have been unsubscribed.",
    }
