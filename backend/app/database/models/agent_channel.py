"""Agent channel bindings — which delivery channel(s) an Agent serves.

Shared omnichannel infrastructure used by the Chat Platform (website widget,
WhatsApp, SMS, email, API). A single :class:`~app.database.models.agent.Agent`
can be bound to multiple channels via one ``agent_channels`` row per channel.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ChannelType:
    chat = "chat"
    whatsapp = "whatsapp"
    email = "email"
    api = "api"
    voice = "voice"
    ALL = {chat, whatsapp, email, api, voice}


class ChannelStatus:
    active = "active"
    paused = "paused"
    disabled = "disabled"
    ALL = {active, paused, disabled}


class AgentChannel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Which channel(s) an Agent serves."""

    __tablename__ = "agent_channels"
    __table_args__ = (
        UniqueConstraint("agent_id", "channel", name="uq_agent_channels_agent_channel"),
        # One tenant may claim a routing identifier per channel, ever. NULL
        # identifiers (channels without one) do not collide in Postgres.
        UniqueConstraint(
            "channel", "routing_identifier", name="uq_agent_channels_routing_identifier"
        ),
        Index("ix_agent_channels_agent_id", "agent_id"),
        Index("ix_agent_channels_organization_id", "organization_id"),
        Index("ix_agent_channels_channel", "channel"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="CASCADE"),
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ChannelType.chat
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ChannelStatus.active,
        server_default=ChannelStatus.active,
    )
    # Channel-specific binding (e.g. phone number for SMS/WhatsApp) + free config.
    phone_number: Mapped[Optional[str]] = mapped_column(String(32))
    # Canonical inbound-routing identifier claimed by this binding:
    # WhatsApp phone_number_id, Instagram account id, voice number, or
    # inbound email address. Unique per channel (see __table_args__) so two
    # tenants can never claim the same identifier, even racing.
    routing_identifier: Mapped[Optional[str]] = mapped_column(String(254))
    # Ownership proof state. Inbound webhooks route only to verified
    # bindings; claiming an identifier alone never routes traffic.
    identifier_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    identifier_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    # SHA-256 hash of the outstanding ownership challenge code (email/voice
    # code-entry proof). The plaintext code is delivered to the claimed
    # identifier itself and never stored or returned to the claimant.
    verification_challenge_hash: Mapped[Optional[str]] = mapped_column(String(64))
    verification_challenge_expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    provider: Mapped[Optional[str]] = mapped_column(String(40))
    configuration: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )


# Channels whose routing identifier must be ownership-verified before any
# inbound webhook may route to the binding.
VERIFICATION_REQUIRED_CHANNELS = frozenset({"whatsapp", "instagram", "voice", "email"})


def verification_status(row: "AgentChannel") -> str:
    """``verified`` | ``pending_verification`` | ``not_required`` for a binding."""
    if row.channel not in VERIFICATION_REQUIRED_CHANNELS or not row.routing_identifier:
        return "not_required"
    return "verified" if row.identifier_verified else "pending_verification"
