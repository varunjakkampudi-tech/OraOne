"""Booking-request capture and lifecycle.

Capture is idempotent and deduped: a retried submission (same visitor
session + ``idempotency_key``) or a repeat of the same live request (same
contact + service + preferred time in the same project) returns the
existing row instead of creating a second one. The partial unique indexes
on ``booking_requests`` enforce this when two submissions arrive at the
same moment; the loser of that race re-reads the winner.

A request starts as ``requested``. Only the team can confirm it, through
:func:`apply_status_change`; nothing here ever marks a visitor's request
confirmed on capture.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.booking_request import (
    BookingRequest,
    BookingRequestStatus,
)
from app.services.visitor_service import normalize_email, normalize_phone

# A preferred instant slightly in the past is clock skew or a slow form,
# not a booking for yesterday; anything older is refused honestly.
_PAST_GRACE = timedelta(minutes=15)

# Allowed team moves. Declined/cancelled requests reopen to ``requested``
# first, so confirming is always a deliberate step from an open request.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    BookingRequestStatus.requested: {
        BookingRequestStatus.confirmed,
        BookingRequestStatus.declined,
        BookingRequestStatus.cancelled,
    },
    BookingRequestStatus.confirmed: {BookingRequestStatus.cancelled},
    BookingRequestStatus.declined: {BookingRequestStatus.requested},
    BookingRequestStatus.cancelled: {BookingRequestStatus.requested},
}

_STATUS_DETAIL = {
    BookingRequestStatus.requested: (
        "Booking request received. The business has not confirmed it yet; "
        "they will contact you to confirm."
    ),
    BookingRequestStatus.confirmed: ("This booking is confirmed by the business."),
    BookingRequestStatus.declined: (
        "The business could not take this booking request. "
        "Please contact them to choose another time."
    ),
    BookingRequestStatus.cancelled: "This booking request was cancelled.",
}


class BookingRequestError(ValueError):
    """Visitor-facing validation failure (HTTP 422 at the route)."""


class BookingRequestConflict(RuntimeError):
    """The submission clashes with an existing row (HTTP 409)."""


def status_detail(status_value: str) -> str:
    return _STATUS_DETAIL.get(
        status_value, "Booking request received. It is not confirmed yet."
    )


def _clean(value: Optional[str], limit: int) -> Optional[str]:
    if value is None:
        return None
    cleaned = " ".join(value.split())[:limit].strip()
    return cleaned or None


def _norm_text(value: str) -> str:
    return " ".join(value.casefold().split())


def _phone_digits(value: Optional[str]) -> str:
    return re.sub(r"\D", "", value or "")


def validate_contact(
    email: Optional[str], phone: Optional[str]
) -> tuple[Optional[str], Optional[str]]:
    """Normalise contact details, refusing unusable ones."""
    clean_email = normalize_email(email) if email else None
    if email and clean_email is None:
        raise BookingRequestError("That email address does not look valid.")
    clean_phone = normalize_phone(phone) if phone else None
    if phone:
        digits = _phone_digits(clean_phone)
        if not 7 <= len(digits) <= 15:
            raise BookingRequestError("That phone number does not look valid.")
        clean_phone = clean_phone[:40] if clean_phone else None
    if not clean_email and not clean_phone:
        raise BookingRequestError("Provide at least an email or phone.")
    return clean_email, clean_phone


def validate_preferred_at(
    preferred_at: Optional[datetime], *, now: Optional[datetime] = None
) -> Optional[datetime]:
    if preferred_at is None:
        return None
    if preferred_at.tzinfo is None:
        raise BookingRequestError(
            "Include a timezone offset with the preferred date and time."
        )
    moment = preferred_at.astimezone(timezone.utc)
    current = now or datetime.now(timezone.utc)
    if moment < current - _PAST_GRACE:
        raise BookingRequestError(
            "That preferred time has already passed. Please choose a future time."
        )
    return moment


def dedupe_key_for(
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    service_name: str,
    preferred_at: Optional[datetime],
    preferred_text: Optional[str],
    contact_email: Optional[str],
    contact_phone: Optional[str],
) -> str:
    """Stable fingerprint of one live request in one project."""
    contact = contact_email or _phone_digits(contact_phone)
    if preferred_at is not None:
        preferred = preferred_at.astimezone(timezone.utc).isoformat()
    else:
        preferred = _norm_text(preferred_text or "")
    raw = "|".join(
        [
            str(organization_id),
            str(project_id),
            contact,
            _norm_text(service_name),
            preferred,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def _by_idempotency_key(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    widget_session_id: Optional[uuid.UUID],
    idempotency_key: Optional[str],
) -> Optional[BookingRequest]:
    if widget_session_id is None or not idempotency_key:
        return None
    return await session.scalar(
        select(BookingRequest)
        .where(BookingRequest.organization_id == organization_id)
        .where(BookingRequest.project_id == project_id)
        .where(BookingRequest.widget_session_id == widget_session_id)
        .where(BookingRequest.idempotency_key == idempotency_key)
        .limit(1)
    )


async def _live_duplicate(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    dedupe_key: str,
) -> Optional[BookingRequest]:
    return await session.scalar(
        select(BookingRequest)
        .where(BookingRequest.organization_id == organization_id)
        .where(BookingRequest.project_id == project_id)
        .where(BookingRequest.dedupe_key == dedupe_key)
        .where(BookingRequest.status.in_(BookingRequestStatus.LIVE))
        .order_by(BookingRequest.created_at.desc())
        .limit(1)
    )


async def create_booking_request(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    service_name: str,
    preferred_at: Optional[datetime] = None,
    preferred_text: Optional[str] = None,
    contact_name: Optional[str] = None,
    contact_email: Optional[str] = None,
    contact_phone: Optional[str] = None,
    notes: Optional[str] = None,
    widget_id: Optional[uuid.UUID] = None,
    widget_session_id: Optional[uuid.UUID] = None,
    conversation_id: Optional[uuid.UUID] = None,
    lead_id: Optional[uuid.UUID] = None,
    idempotency_key: Optional[str] = None,
    source: str = "widget",
    now: Optional[datetime] = None,
) -> tuple[BookingRequest, bool]:
    """Store a request, or return the identical live one.

    Returns ``(row, created)``. ``created`` is False when the submission
    was a retry/repeat and the existing row is returned unchanged — its
    status is whatever the team has set, never upgraded by resubmitting.
    The caller commits.
    """
    clean_service = _clean(service_name, 200)
    if not clean_service:
        raise BookingRequestError("Tell us which service you would like to book.")
    clean_text = _clean(preferred_text, 200)
    moment = validate_preferred_at(preferred_at, now=now)
    if moment is None and not clean_text:
        raise BookingRequestError(
            "Tell us a preferred date and time, or describe when suits you."
        )
    clean_email, clean_phone = validate_contact(contact_email, contact_phone)
    clean_key = _clean(idempotency_key, 80)
    key = dedupe_key_for(
        organization_id=organization_id,
        project_id=project_id,
        service_name=clean_service,
        preferred_at=moment,
        preferred_text=clean_text,
        contact_email=clean_email,
        contact_phone=clean_phone,
    )

    async def existing() -> Optional[BookingRequest]:
        prior = await _by_idempotency_key(
            session,
            organization_id=organization_id,
            project_id=project_id,
            widget_session_id=widget_session_id,
            idempotency_key=clean_key,
        )
        if prior is not None:
            if prior.dedupe_key != key:
                raise BookingRequestConflict(
                    "This idempotency_key was already used for a different "
                    "booking request. Use a new key for a new request."
                )
            return prior
        return await _live_duplicate(
            session,
            organization_id=organization_id,
            project_id=project_id,
            dedupe_key=key,
        )

    found = await existing()
    if found is not None:
        return found, False

    row = BookingRequest(
        organization_id=organization_id,
        project_id=project_id,
        widget_id=widget_id,
        widget_session_id=widget_session_id,
        conversation_id=conversation_id,
        lead_id=lead_id,
        service_name=clean_service,
        preferred_at=moment,
        preferred_text=clean_text,
        contact_name=_clean(contact_name, 160),
        contact_email=clean_email,
        contact_phone=clean_phone,
        notes=(notes or "").strip()[:2000] or None,
        status=BookingRequestStatus.requested,
        source=source,
        idempotency_key=clean_key,
        dedupe_key=key,
    )
    try:
        # Savepoint: a concurrent identical submission wins the unique
        # index, and this request then returns the winner instead of
        # failing or duplicating.
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError:
        found = await existing()
        if found is None:
            raise
        return found, False
    return row, True


def apply_status_change(
    row: BookingRequest,
    *,
    new_status: Optional[str],
    scheduled_at: Optional[datetime] = None,
    scheduled_at_set: bool = False,
    owner_note: Optional[str] = None,
    owner_note_set: bool = False,
    actor_user_id: Optional[uuid.UUID] = None,
    now: Optional[datetime] = None,
) -> BookingRequest:
    """Apply a team update in place; the caller commits.

    Sending the current status again is a no-op (safe retry). Confirming
    sets ``scheduled_at`` to the team's chosen time, or to the visitor's
    preferred instant when they did not choose another. Reopening a
    declined/cancelled request clears the agreed time.
    """
    if owner_note_set:
        row.owner_note = (owner_note or "").strip()[:1000] or None
    if scheduled_at_set and scheduled_at is not None:
        if scheduled_at.tzinfo is None:
            raise BookingRequestError(
                "Include a timezone offset with the scheduled time."
            )
        row.scheduled_at = scheduled_at.astimezone(timezone.utc)
    if new_status is None or new_status == row.status:
        return row
    if new_status not in BookingRequestStatus.ALL:
        valid = ", ".join(sorted(BookingRequestStatus.ALL))
        raise BookingRequestError(f"Invalid status. Allowed: {valid}.")
    if new_status not in ALLOWED_TRANSITIONS.get(row.status, set()):
        raise BookingRequestConflict(
            f"A {row.status} booking request cannot move directly to "
            f"{new_status}."
            + (
                " Reopen it to requested first."
                if new_status == BookingRequestStatus.confirmed
                else ""
            )
        )
    row.status = new_status
    row.status_changed_at = now or datetime.now(timezone.utc)
    row.status_changed_by = actor_user_id
    if new_status == BookingRequestStatus.confirmed:
        if row.scheduled_at is None:
            row.scheduled_at = row.preferred_at
    elif new_status == BookingRequestStatus.requested:
        row.scheduled_at = None
    return row
