"""AiAuxiliaryCall — one settled model call that produced no reply row.

Reply paths store their cost on the message they create
(``metadata.cost_usd``). Auxiliary calls — conversation titles,
follow-up suggestions, scope classification, embeddings, workflow AI
steps and simulations — settle against the same usage counters but
left no per-call record, so the Super Admin AI page could only report
reply cost and had to call it a floor. One row per settled auxiliary
call (written by ``usage_service.settle_ai_call`` when the reservation
carries a purpose) makes that spend attributable by purpose.

Counts and catalogue cost only: no prompt, reply or visitor content.
``cost_status`` is ``recorded`` when the provider reported a token
split and the cost is the catalogue price of that split, or
``estimated`` when no split was reported and the reserved estimate is
what the usage counters kept.
"""

from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AiAuxiliaryCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ai_auxiliary_calls"
    __table_args__ = (
        Index(
            "ix_ai_auxiliary_calls_org_created",
            "organization_id",
            "created_at",
        ),
        Index("ix_ai_auxiliary_calls_purpose_created", "purpose", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Fixed caller labels: title, follow_up_suggestions,
    # scope_classification, document_embedding, query_embedding,
    # website_embedding, workflow, simulation.
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    prompt_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    completion_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Catalogue cost in micro-USD, matching the usage-counter unit.
    cost_micro_usd: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    cost_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="estimated", server_default="estimated"
    )
