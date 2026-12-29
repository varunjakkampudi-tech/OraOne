"""Calling records: outbound campaigns, their attempts, and inbound usage.

A ``CallCampaign`` is a named batch of leads to call in one project. Planning
creates one ``CallAttempt`` per lead: ``queued`` when the outreach policy allows
the call, or ``skipped`` with a plain-language ``skip_reason`` when it does not.
An ``InboundCallUsage`` row is the durable metering record for one answered
inbound call, keyed by the provider call id so webhook retries cannot count
the same call twice. Every row carries ``organization_id`` and every query
must filter on it.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class CampaignStatus:
    draft = "draft"
    running = "running"
    paused = "paused"
    completed = "completed"

    ALL = ("draft", "running", "paused", "completed")


class AttemptStatus:
    queued = "queued"
    calling = "calling"
    completed = "completed"
    failed = "failed"
    skipped = "skipped"

    ALL = ("queued", "calling", "completed", "failed", "skipped")
    #: Attempts that count toward the per-lead daily cap.
    COUNTED = ("calling", "completed", "failed")


class CallCampaign(Base):
    __tablename__ = "call_campaigns"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'running', 'paused', 'completed')",
            name="ck_call_campaigns_status",
        ),
        Index("ix_call_campaigns_organization_id", "organization_id"),
        Index("ix_call_campaigns_project_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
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
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=CampaignStatus.draft,
        server_default=CampaignStatus.draft,
    )
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="UTC", server_default="UTC"
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CallAttempt(Base):
    __tablename__ = "call_attempts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'calling', 'completed', 'failed', 'skipped')",
            name="ck_call_attempts_status",
        ),
        Index("ix_call_attempts_organization_id", "organization_id"),
        Index("ix_call_attempts_campaign_status", "campaign_id", "status"),
        Index("ix_call_attempts_lead_attempted", "lead_id", "attempted_at"),
        Index("ix_call_attempts_twilio_call_sid", "twilio_call_sid", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("call_campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=AttemptStatus.queued,
        server_default=AttemptStatus.queued,
    )
    skip_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    twilio_call_sid: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    attempted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    outcome: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class InboundCallUsage(Base):
    """Metering record for one answered inbound call.

    Written when the call is admitted, before the greeting is served, with
    ``reserved_minutes`` set to the maximum call length rounded up. Until the
    call-end status callback settles the row (see
    ``app.services.calls.settling.settle_inbound_call``), the full
    reservation is what counts against the organization's minute and spend
    caps — the same treatment an outbound attempt with an unknown duration
    gets. After settling, ``actual_minutes`` (the reported duration rounded
    up) counts instead: under-use frees headroom and overage past the
    reservation is counted in full, never hidden. ``twilio_call_sid`` is
    unique, so a retried webhook finds this row and does not meter or settle
    the call twice. No caller number is stored.
    """

    __tablename__ = "inbound_call_usage"
    __table_args__ = (
        CheckConstraint(
            "reserved_minutes > 0",
            name="ck_inbound_call_usage_reserved_minutes",
        ),
        CheckConstraint(
            "actual_duration_seconds IS NULL OR actual_duration_seconds >= 0",
            name="ck_inbound_call_usage_actual_duration",
        ),
        CheckConstraint(
            "actual_minutes IS NULL OR actual_minutes >= 0",
            name="ck_inbound_call_usage_actual_minutes",
        ),
        CheckConstraint(
            "settled_cost_inr IS NULL OR settled_cost_inr >= 0",
            name="ck_inbound_call_usage_settled_cost",
        ),
        CheckConstraint(
            "cost_source IS NULL OR cost_source IN ('provider', 'estimated_rate')",
            name="ck_inbound_call_usage_cost_source",
        ),
        CheckConstraint(
            "call_status IS NULL OR call_status IN "
            "('completed', 'busy', 'no-answer', 'failed', 'canceled')",
            name="ck_inbound_call_usage_call_status",
        ),
        # A row is either unsettled (no actuals at all) or settled (duration,
        # billed minutes, final status and settled_at recorded together).
        # Cost may stay null on a settled row when no rate is configured.
        CheckConstraint(
            "(settled_at IS NULL AND actual_duration_seconds IS NULL "
            "AND actual_minutes IS NULL AND call_status IS NULL "
            "AND settled_cost_inr IS NULL AND cost_source IS NULL) "
            "OR (settled_at IS NOT NULL AND actual_duration_seconds IS NOT NULL "
            "AND actual_minutes IS NOT NULL AND call_status IS NOT NULL "
            "AND (settled_cost_inr IS NULL) = (cost_source IS NULL))",
            name="ck_inbound_call_usage_settlement",
        ),
        Index("ix_inbound_call_usage_organization_id", "organization_id"),
        Index("ix_inbound_call_usage_org_started", "organization_id", "started_at"),
        Index(
            "ix_inbound_call_usage_twilio_call_sid",
            "twilio_call_sid",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    twilio_call_sid: Mapped[str] = mapped_column(String(64), nullable=False)
    reserved_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_duration_seconds: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    actual_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    settled_cost_inr: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    cost_source: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    call_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    settled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
