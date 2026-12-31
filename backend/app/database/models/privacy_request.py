"""Data-subject (privacy) requests recorded by platform administrators.

A row is the operator's tracking record for a privacy request that
arrived through an existing channel (team mailbox, contact form, or a
customer's account settings). There is deliberately no public intake
endpoint and no automatic execution here: recording a request never
exports, corrects or deletes anything. An administrator verifies the
requester's identity outside this table (never store identity
documents or secrets in ``summary``), carries the work out through the
existing account controls, and only then marks the request completed
with a note saying what was done.

``due_at`` is an internal operating target (30 days from receipt),
not a legal deadline promised to the requester; the console labels it
as such. The table is platform/global operator data with the
service-only RLS shape (migration ``0099``): visible and writable
only in the explicit service context the platform-admin dependency
stamps after verifying the platform role.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PrivacyRequestType:
    """What the person asked for, in plain categories."""

    ACCESS = "access"
    EXPORT = "export"
    CORRECTION = "correction"
    DELETION = "deletion"
    WITHDRAW_CONSENT = "withdraw_consent"
    OTHER = "other"
    ALL = (ACCESS, EXPORT, CORRECTION, DELETION, WITHDRAW_CONSENT, OTHER)


class PrivacyRequestStatus:
    """Operator workflow state for one privacy request.

    ``received`` → ``identity_verification`` → ``in_progress`` (the
    move into ``in_progress`` records that identity was verified) →
    ``completed``. Any open state may be ``rejected`` with a reason.
    A closed request may be reopened: back to ``in_progress`` when
    identity was already verified, otherwise back to ``received``.
    """

    RECEIVED = "received"
    IDENTITY_VERIFICATION = "identity_verification"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    REJECTED = "rejected"
    ALL = (RECEIVED, IDENTITY_VERIFICATION, IN_PROGRESS, COMPLETED, REJECTED)
    OPEN = (RECEIVED, IDENTITY_VERIFICATION, IN_PROGRESS)
    CLOSED = (COMPLETED, REJECTED)


class PrivacyRequestSource:
    """Existing channel the request arrived through (no public intake)."""

    EMAIL = "email"
    CONTACT_FORM = "contact_form"
    ACCOUNT_SETTINGS = "account_settings"
    OTHER = "other"
    ALL = (EMAIL, CONTACT_FORM, ACCOUNT_SETTINGS, OTHER)


class DataSubjectRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "data_subject_requests"
    __table_args__ = (
        CheckConstraint(
            "request_type IN ('access', 'export', 'correction', 'deletion', "
            "'withdraw_consent', 'other')",
            name="ck_data_subject_requests_request_type",
        ),
        CheckConstraint(
            "status IN ('received', 'identity_verification', 'in_progress', "
            "'completed', 'rejected')",
            name="ck_data_subject_requests_status",
        ),
        CheckConstraint(
            "source IN ('email', 'contact_form', 'account_settings', 'other')",
            name="ck_data_subject_requests_source",
        ),
        Index("ix_data_subject_requests_status", "status"),
        Index("ix_data_subject_requests_due_at", "due_at"),
        Index("ix_data_subject_requests_assigned_to", "assigned_to_user_id"),
    )

    request_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=PrivacyRequestStatus.RECEIVED,
        server_default=PrivacyRequestStatus.RECEIVED,
    )
    source: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=PrivacyRequestSource.EMAIL,
        server_default=PrivacyRequestSource.EMAIL,
    )
    # Who asked, as recorded by the administrator. Kept minimal: a
    # contact email and optional name; never identity documents.
    requester_email: Mapped[str] = mapped_column(String(255), nullable=False)
    requester_name: Mapped[Optional[str]] = mapped_column(String(160))
    # The account the request is about, when it is known. SET NULL so
    # deleting the account never deletes the tracking record itself.
    subject_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # Internal operating target (received + 30 days), not a legal
    # deadline. Stored so the queue can sort/filter by it.
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    assigned_to_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
    assigned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    identity_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    identity_verified_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
    status_changed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    status_changed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
    # What was done (completed) or why it was refused (rejected).
    # Required by the service for both closing moves.
    completion_note: Mapped[Optional[str]] = mapped_column(Text)
    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
