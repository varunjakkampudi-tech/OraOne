"""Shared helpers for the AI chat API."""

from __future__ import annotations
import logging
import uuid
from typing import Optional
from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.conversation import (
    Conversation,
)
from app.database.models.message import Message
from app.middleware.org_context import OrgContext
from app.schemas.chat import (
    ChatMessageOut,
)
from app.services.agent_runtime import sender_to_role

from app.services.audit import audit

log = logging.getLogger("app.api.chat")


# ─────────────────────────── helpers ───────────────────────────


def _msg_out(m: Message) -> ChatMessageOut:
    return ChatMessageOut(
        id=m.id,
        conversation_id=m.conversation_id,
        role=sender_to_role(m.sender),
        content=m.message,
        token_count=m.token_count,
        metadata=m.metadata_ or {},
        created_at=m.created_at,
    )


def _visible_to(ctx: OrgContext) -> ColumnElement[bool]:
    """Threads a staff member may open: their own, plus customer threads.

    Customer conversations (website widget, channels) have no staff owner —
    ``user_id`` is NULL — and the inbox reads them through this surface, so
    owner-only scoping made every widget conversation 404 in the inbox.
    Another member's personal thread (``user_id`` set to them) stays
    private, and the organization check still isolates tenants.
    """
    return or_(
        Conversation.user_id == ctx.user_id,
        Conversation.user_id.is_(None),
    )


async def _load_thread(
    session: AsyncSession, ctx: OrgContext, conversation_id: uuid.UUID
) -> Optional[Conversation]:
    """Tenant-scoped fetch of a visible thread. ``None`` 404s on any miss."""
    q = (
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .where(Conversation.organization_id == ctx.organization_id)
        .where(_visible_to(ctx))
        .where(Conversation.deleted_at.is_(None))
    )
    return await session.scalar(q)


def _audit(
    action: str, ctx: OrgContext, *, resource_id: str, meta: Optional[dict] = None
) -> None:
    audit(
        action,
        resource="conversation",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        resource_id=resource_id,
        meta=meta,
    )


# ─────────────────────── conversation CRUD ─────────────────────
