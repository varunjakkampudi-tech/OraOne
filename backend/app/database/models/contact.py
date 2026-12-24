"""Public-facing marketing forms — contact submissions + newsletter signups.

Replaces the legacy MongoDB-backed collections (contact_submissions,
newsletter) now that MongoDB is no longer part of the deployed stack —
see app/api/contact/routes.py.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ContactSubmission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "contact_submissions"

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    company: Mapped[Optional[str]] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="contact", server_default="contact"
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
