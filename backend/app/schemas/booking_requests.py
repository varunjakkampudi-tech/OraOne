"""Schemas for booking requests.

Two surfaces:
* **Public** (visitor, via the widget) — submit a request and learn its
  honest state. The response never claims a booking is confirmed unless
  the team has actually confirmed it.
* **Owner** (authenticated, project-scoped) — list requests and move them
  between ``requested`` / ``confirmed`` / ``declined`` / ``cancelled``.

Length caps match the table columns so oversized public input is a 422,
never a stored blob or a database error.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\-]{0,79}$")


def _strip(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _require_aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is not None and value.tzinfo is None:
        raise ValueError(
            "Include a timezone offset, for example 2026-12-24T10:00:00+05:30."
        )
    return value


class WidgetBookingRequest(BaseModel):
    """A visitor asking the business to book a service.

    ``service`` plus at least one of ``preferred_at`` / ``preferred_text``
    plus at least one of ``email`` / ``phone`` are required. Generate one
    ``idempotency_key`` per form attempt and reuse it only when retrying
    that same submission; a new request needs a new key.
    """

    public_key: str = Field(max_length=128)
    visitor_id: str = Field(max_length=80)
    service: str = Field(min_length=1, max_length=200)
    preferred_at: Optional[datetime] = None
    preferred_text: Optional[str] = Field(default=None, max_length=200)
    name: Optional[str] = Field(default=None, max_length=160)
    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=40)
    notes: Optional[str] = Field(default=None, max_length=2000)
    idempotency_key: Optional[str] = Field(default=None, max_length=80)

    @field_validator("service")
    @classmethod
    def _service_clean(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Tell us which service you would like to book.")
        return cleaned

    @field_validator("preferred_text", "name", "email", "phone", "notes")
    @classmethod
    def _optional_clean(cls, value: Optional[str]) -> Optional[str]:
        return _strip(value)

    @field_validator("preferred_at")
    @classmethod
    def _preferred_at_aware(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _require_aware(value)

    @field_validator("idempotency_key")
    @classmethod
    def _idempotency_key_shape(cls, value: Optional[str]) -> Optional[str]:
        cleaned = _strip(value)
        if cleaned is not None and not _IDEMPOTENCY_KEY.match(cleaned):
            raise ValueError("Invalid idempotency_key.")
        return cleaned

    @model_validator(mode="after")
    def _required_parts(self) -> "WidgetBookingRequest":
        if self.preferred_at is None and not self.preferred_text:
            raise ValueError(
                "Tell us a preferred date and time, or describe when suits you."
            )
        if not self.email and not self.phone:
            raise ValueError("Provide at least an email or phone.")
        return self


class WidgetBookingCancelRequest(BaseModel):
    """A visitor cancelling their own still-requested booking.

    The booking id travels in the path; the visitor proves ownership
    with the same ``public_key`` + ``visitor_id`` + session-token header
    used to create the request. No contact details are accepted here:
    knowing an email or phone must never be enough to cancel.
    """

    public_key: str = Field(max_length=128)
    visitor_id: str = Field(max_length=80)


class WidgetBookingResponse(BaseModel):
    """Honest state of a submitted request, for the visitor."""

    ok: bool = True
    booking_request_id: uuid.UUID
    # requested | confirmed | declined | cancelled — exactly as stored.
    status: str
    # True when this submission matched an earlier identical request and
    # no second row was created.
    deduped: bool = False
    # Cancel only: True when the booking was already cancelled and this
    # repeat cancel changed nothing (idempotent retry).
    already_cancelled: bool = False
    service: str
    preferred_at: Optional[datetime] = None
    preferred_text: Optional[str] = None
    # Agreed time; only set once the team has confirmed.
    scheduled_at: Optional[datetime] = None
    detail: str


class BookingRequestRead(BaseModel):
    """One booking request, for the team."""

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    widget_id: Optional[uuid.UUID] = None
    conversation_id: Optional[uuid.UUID] = None
    lead_id: Optional[uuid.UUID] = None
    service_name: str
    preferred_at: Optional[datetime] = None
    preferred_text: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    notes: Optional[str] = None
    status: str
    owner_note: Optional[str] = None
    status_changed_at: Optional[datetime] = None
    status_changed_by: Optional[uuid.UUID] = None
    source: str
    created_at: datetime
    updated_at: datetime


class BookingRequestUpdate(BaseModel):
    """Team update: move the status, set the agreed time, keep a note.

    ``status`` must be a move the lifecycle allows (see the service);
    sending the current status again is a harmless no-op. ``owner_note``
    set to null clears it; omitting it leaves it unchanged.

    Confirming (or rescheduling a confirmed booking) into a time another
    confirmed booking already covers is refused with 409. Resend the
    same update with ``override_slot_conflict`` true only when both
    bookings should genuinely go ahead.
    """

    status: Optional[str] = Field(default=None, max_length=20)
    scheduled_at: Optional[datetime] = None
    owner_note: Optional[str] = Field(default=None, max_length=1000)
    override_slot_conflict: bool = False

    @field_validator("status")
    @classmethod
    def _status_clean(cls, value: Optional[str]) -> Optional[str]:
        cleaned = _strip(value)
        return cleaned.lower() if cleaned else None

    @field_validator("scheduled_at")
    @classmethod
    def _scheduled_at_aware(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _require_aware(value)

    @field_validator("owner_note")
    @classmethod
    def _owner_note_clean(cls, value: Optional[str]) -> Optional[str]:
        return _strip(value)
