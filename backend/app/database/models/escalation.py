"""Escalation — a visitor question the assistant could not answer (human handoff).

Each handoff becomes one persistent row, scoped to an organization and project.
The row carries its own state: who owns it, whether the team has been told, and
how many delivery attempts have been made. A handoff therefore survives a
restart, an SMTP outage, or a worker crash, and it is visible in the dashboard
whether or not the notification went out.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class EscalationStatus:
    open = "open"
    assigned = "assigned"
    resolved = "resolved"
    ALL = {open, assigned, resolved}


class NotifyStatus:
    pending = "pending"
    sent = "sent"
    failed = "failed"
    dead_letter = "dead_letter"
    no_recipients = "no_recipients"


class Escalation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "escalations"
    __table_args__ = (
        Index(
            "ix_escalations_org_project_status",
            "organization_id",
            "project_id",
            "status",
        ),
        Index("ix_escalations_notify_due", "notify_status", "next_attempt_at"),
        # One open escalation per widget visitor session that has no
        # conversation (the conversation case has its own index from
        # migration 0068). Makes repeat requests safe when they arrive
        # at the same moment; the service refreshes the winning row.
        Index(
            "uq_escalations_one_open_per_widget_session",
            "widget_session_id",
            unique=True,
            postgresql_where=text(
                "widget_session_id IS NOT NULL AND conversation_id IS NULL "
                "AND status <> 'resolved'"
            ),
            sqlite_where=text(
                "widget_session_id IS NOT NULL AND conversation_id IS NULL "
                "AND status <> 'resolved'"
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
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
    )
    # Visitor session that raised this item without a conversation.
    # The dedupe key for repeat requests from one visitor; see the
    # partial unique index above.
    widget_session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("widget_sessions.id", ondelete="SET NULL"),
    )
    channel: Mapped[str] = mapped_column(String(40), nullable=False)
    # Scrubbed, length-capped visitor question. Never a raw transcript.
    question: Mapped[str] = mapped_column(Text, nullable=False)

    contact_name: Mapped[Optional[str]] = mapped_column(String(160))
    contact_email: Mapped[Optional[str]] = mapped_column(String(255))
    contact_phone: Mapped[Optional[str]] = mapped_column(String(40))
    has_contact: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=EscalationStatus.open
    )
    assigned_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # When a person on the team first replied to the customer for this escalation.
    first_reply_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # Team response target. Overdue means open past this time and not resolved.
    due_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # Internal notes for the team: [{"at": iso, "user_id": str, "text": str}].
    # Never sent to the visitor.
    internal_notes: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )

    notify_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=NotifyStatus.pending
    )
    notify_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # Team addresses that already received the alert. A retry sends only to the rest.
    notified_addresses: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    # Error class only (for example "delivery_failed"), never an address or body.
    last_error: Mapped[Optional[str]] = mapped_column(String(80))

    # Teach-from-escalation: the knowledge document created from this
    # question and the team's answer, who taught it and when. The
    # document is the source of truth for the answer text; only ids
    # and the timestamp live here. SET NULL if the document is removed
    # so the item can be taught again.
    taught_document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="SET NULL"),
    )
    taught_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    taught_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
