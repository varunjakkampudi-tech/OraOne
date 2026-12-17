"""Conversation repository."""

from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import exists, or_, select

from app.database.models.conversation import Conversation, ConversationStatus
from app.database.models.message import Message
from app.services.search_terms import ilike
from app.database.repositories.base import BaseRepository
from app.database.repositories.org_scoped import OrgScopedRepository


class ConversationRepository(BaseRepository[Conversation]):
    model = Conversation

    async def list_for_org(
        self,
        organization_id: uuid.UUID,
        *,
        status: Optional[ConversationStatus] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Conversation]:
        q = (
            select(Conversation)
            .where(Conversation.organization_id == organization_id)
            .where(Conversation.deleted_at.is_(None))
            .order_by(Conversation.started_at.desc())
            .limit(limit)
            .offset(offset)
        )
        if status is not None:
            q = q.where(Conversation.status == status)
        return list((await self.session.scalars(q)).all())

    async def list_for_agent(
        self, agent_id: uuid.UUID, *, limit: int = 50
    ) -> list[Conversation]:
        q = (
            select(Conversation)
            .where(Conversation.agent_id == agent_id)
            .where(Conversation.deleted_at.is_(None))
            .order_by(Conversation.started_at.desc())
            .limit(limit)
        )
        return list((await self.session.scalars(q)).all())


class OrgScopedConversationRepository(OrgScopedRepository[Conversation]):
    """Tenant-aware Conversation repo — pinned to the request's org."""

    model = Conversation

    async def list_filtered(
        self,
        *,
        status: Optional[ConversationStatus] = None,
        agent_id: Optional[uuid.UUID] = None,
        project_id: Optional[uuid.UUID] = None,
        search: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Conversation]:
        q = (
            select(Conversation)
            .where(Conversation.organization_id == self.organization_id)
            .where(Conversation.deleted_at.is_(None))
            # id tiebreaker keeps offset pagination stable between pages.
            .order_by(Conversation.started_at.desc(), Conversation.id.desc())
            .limit(limit)
            .offset(offset)
        )
        if status is not None:
            q = q.where(Conversation.status == status)
        if agent_id is not None:
            q = q.where(Conversation.agent_id == agent_id)
        if project_id is not None:
            q = q.where(Conversation.project_id == project_id)
        if search and search.strip():
            msg_match = exists().where(
                (Message.conversation_id == Conversation.id)
                & ilike(Message.message, search)
            )
            q = q.where(
                or_(
                    ilike(Conversation.title, search),
                    ilike(Conversation.customer_name, search),
                    ilike(Conversation.customer_email, search),
                    ilike(Conversation.customer_phone, search),
                    msg_match,
                )
            )
        return list((await self.session.scalars(q)).all())
