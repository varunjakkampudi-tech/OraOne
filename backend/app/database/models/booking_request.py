"""BookingRequest — a visitor asking the business to book a service.

A booking request is a *request*, never a confirmed booking: it starts as
``requested`` and only a person on the team can move it to ``confirmed``
(or ``declined`` / ``cancelled``) through the owner API. Nothing in the
capture path may tell a visitor their booking is confirmed.

Rows are tenant-scoped via ``organization_id`` + ``project_id`` (resolved
server-side from the widget, never supplied by the visitor) and keep their
provenance (widget, visitor session, conversation, lead) so the team can
see where the request came from.

Repeat submissions are deduped by the database, not only by look-up:
``dedupe_key`` hashes org + project + contact + service + preferred time,
and a partial unique index allows one live (``requested``/``confirmed``)
row per key. A declined/cancelled row does not block a fresh request for
the same slot. ``idempotency_key`` (client-generated per form attempt,
scoped to the visitor session) makes a retried submission return the
original row instead of creating a second one.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class BookingRequestStatus:
    requested = "requested"
    confirmed = "confirmed"
    declined = "declined"
    cancelled = "cancelled"
    ALL = {requested, confirmed, declined, cancelled}
    # Statuses that still hold the slot for dedupe purposes.
    LIVE = (requested, confirmed)


class BookingRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "booking_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('requested', 'confirmed', 'declined', 'cancelled')",
            name="ck_booking_requests_status",
        ),
        CheckConstraint(
            "preferred_at IS NOT NULL OR preferred_text IS NOT NULL",
            name="ck_booking_requests_preferred",
        ),
        CheckConstraint(
            "contact_email IS NOT NULL OR contact_phone IS NOT NULL",
            name="ck_booking_requests_contact",
        ),
        Index(
            "ix_booking_requests_org_project_status",
            "organization_id",
            "project_id",
            "status",
        ),
        Index(
            "ix_booking_requests_org_project_created",
            "organization_id",
            "project_id",
            "created_at",
        ),
        Index("ix_booking_requests_lead_id", "lead_id"),
        Index("ix_booking_requests_widget_session_id", "widget_session_id"),
        # One live request per dedupe key; declined/cancelled history
        # never blocks a fresh request for the same service and time.
        Index(
            "uq_booking_requests_live_dedupe",
            "dedupe_key",
            unique=True,
            postgresql_where=text("status IN ('requested', 'confirmed')"),
            sqlite_where=text("status IN ('requested', 'confirmed')"),
        ),
        # One row per client idempotency key within a visitor session,
        # whatever its status: a retry returns the original outcome.
        Index(
            "uq_booking_requests_session_idempotency",
            "widget_session_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text(
                "widget_session_id IS NOT NULL AND idempotency_key IS NOT NULL"
            ),
            sqlite_where=text(
                "widget_session_id IS NOT NULL AND idempotency_key IS NOT NULL"
            ),
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Provenance — where the request came from. All optional: a request
    # captured before any chat has no conversation or lead yet.
    widget_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("widgets.id", ondelete="SET NULL"),
    )
    widget_session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("widget_sessions.id", ondelete="SET NULL"),
    )
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
    )
    lead_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="SET NULL"),
    )

    # What the visitor asked for. The service is free text from the
    # visitor; there is no service catalogue to validate it against yet.
    service_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Preferred time as an instant (with offset) and/or the visitor's own
    # words ("tomorrow evening"). At least one is always present.
    preferred_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    preferred_text: Mapped[Optional[str]] = mapped_column(String(200))
    # The agreed time, set only when the team confirms (defaults to the
    # preferred instant when they confirm without choosing another).
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    contact_name: Mapped[Optional[str]] = mapped_column(String(160))
    contact_email: Mapped[Optional[str]] = mapped_column(String(255))
    contact_phone: Mapped[Optional[str]] = mapped_column(String(40))
    # Visitor's own note about the request. Shown to the team.
    notes: Mapped[Optional[str]] = mapped_column(Text)

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=BookingRequestStatus.requested,
        server_default=BookingRequestStatus.requested,
    )
    # Internal team note. Never returned to the visitor.
    owner_note: Mapped[Optional[str]] = mapped_column(Text)
    status_changed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    status_changed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )

    # Owner-notification bookkeeping, internal only (never in any API
    # schema): {event_key: {"addresses": [...], "at": isoformat}} for the
    # "created" event and each status transition, so a retried or repeated
    # notification never re-emails an address that already received it.
    notification_log: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )

    source: Mapped[str] = mapped_column(
        String(40), nullable=False, default="widget", server_default="widget"
    )
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(80))
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<BookingRequest {self.service_name!r} [{self.status}]>"
