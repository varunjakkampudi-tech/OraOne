"""Public-facing marketing forms — contact submissions + newsletter signups.

Replaces the legacy MongoDB-backed collections (contact_submissions,
newsletter) now that MongoDB is no longer part of the deployed stack —
see app/api/contact/routes.py.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SupportTicketStatus:
    """Operator workflow state for a support submission (ticket).

    A submission arrives ``new``; a platform administrator starts work
    (``in_progress``, auto-assigned to that administrator when nobody is
    assigned yet), resolves it (``resolved``, with an optional note), or
    reopens a resolved ticket back to ``in_progress``. Assignment is to
    a platform administrator only. SLA state (start within 24 hours of
    receipt, resolution within 72 hours) is derived from the stored
    timestamps. Reply drafts can be recorded in the console
    (``SupportTicketReply``) but are never sent by the platform yet —
    sending happens from the team mailbox.
    """

    NEW = "new"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    ALL = (NEW, IN_PROGRESS, RESOLVED)


class ContactSubmission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "contact_submissions"
    __table_args__ = (
        CheckConstraint(
            "ticket_status IN ('new', 'in_progress', 'resolved')",
            name="ck_contact_submissions_ticket_status",
        ),
        Index("ix_contact_submissions_ticket_status", "ticket_status"),
        Index("ix_contact_submissions_assigned_to", "assigned_to_user_id"),
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    company: Mapped[Optional[str]] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="contact", server_default="contact"
    )
    # Support-ticket workflow (migration 0098). Existing rows start
    # ``new`` because they were never triaged.
    ticket_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=SupportTicketStatus.NEW,
        server_default=SupportTicketStatus.NEW,
    )
    assigned_to_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
    assigned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    status_changed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    status_changed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
    resolution_note: Mapped[Optional[str]] = mapped_column(Text)


class SupportTicketReplyStatus:
    """Delivery state of a recorded support reply.

    Only ``draft`` exists today: a reply composed in the console is
    recorded for the team mailbox, never sent by the platform. The
    only configured Resend sender is the sign-in code identity, and
    using it for customer replies (with customer answers landing in
    that mailbox) needs an owner decision on the support sender
    identity first. A future sending slice adds its states here with
    a migration; until then no row can claim to have been sent.
    """

    DRAFT = "draft"
    ALL = (DRAFT,)


class SupportTicketReply(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One reply draft recorded against a support ticket.

    Written only by a platform administrator through the console
    (migration ``0100``, service-only RLS). ``status`` stays
    ``draft``: saving a draft sends nothing, and the console labels
    it "not sent" so nobody mistakes the record for delivery.
    """

    __tablename__ = "support_ticket_replies"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft')",
            name="ck_support_ticket_replies_status",
        ),
        Index("ix_support_ticket_replies_ticket", "ticket_id"),
        Index(
            "ix_support_ticket_replies_ticket_created",
            "ticket_id",
            "created_at",
        ),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("contact_submissions.id", ondelete="CASCADE"),
        nullable=False,
    )
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=SupportTicketReplyStatus.DRAFT,
        server_default=SupportTicketReplyStatus.DRAFT,
    )
    author_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )


class NewsletterSubscriber(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One newsletter address and its double opt-in state.

    ``status`` is authoritative: ``pending`` (subscribe requested, not yet
    confirmed — never treated as subscribed), ``confirmed`` (confirmation
    link opened), or ``unsubscribed``. Only SHA-256 hashes of the
    confirmation/unsubscribe tokens are stored; see
    ``app/services/newsletter.py``. ``confirmation_email_sent_at`` is the
    per-address resend-cooldown claim for the current pending cycle:
    stamped when the cycle starts, cleared if the provider refuses the
    confirmation email.
    """

    __tablename__ = "newsletter_subscribers"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'unsubscribed')",
            name="ck_newsletter_subscribers_status",
        ),
    )

    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    unsubscribed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    confirm_token_hash: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    confirm_token_expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    unsubscribe_token_hash: Mapped[Optional[str]] = mapped_column(
        String(64), index=True
    )
    confirmation_email_sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
