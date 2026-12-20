"""Agent API shared helpers (split from routes.py)."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models.agent import Agent
from app.database.models.agent_config import AgentConfig
from app.database.models.knowledge_base import KnowledgeBase
from app.schemas.agents import AgentRead
from app.services import agent_lifecycle

# Default knobs for newly-created AgentConfig sidecars when the caller
# doesn't override them. Mirrors the column defaults so the response
# shape is consistent whether or not config fields were posted.
_DEFAULT_TEMPERATURE = 0.70
_DEFAULT_LANGUAGE = "en-US"


def _stored_knowledge_base_ids(cfg: Optional[AgentConfig]) -> Optional[list[uuid.UUID]]:
    """Read the optional binding without collapsing missing and empty values."""
    if not cfg or not isinstance(cfg.config, dict):
        return None
    if "knowledge_base_ids" not in cfg.config:
        return None
    raw = cfg.config.get("knowledge_base_ids")
    if not isinstance(raw, list):
        return []
    ids: list[uuid.UUID] = []
    for value in raw:
        try:
            ids.append(uuid.UUID(str(value)))
        except (TypeError, ValueError, AttributeError):
            continue
    return ids


async def _validate_knowledge_base_ids(
    session: AsyncSession,
    *,
    knowledge_base_ids: list[uuid.UUID],
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
) -> list[uuid.UUID]:
    """Allow only unique KBs owned by the active organization and project."""
    normalized = list(dict.fromkeys(knowledge_base_ids))
    if not normalized:
        return []

    rows = (
        await session.scalars(
            select(KnowledgeBase.id)
            .where(KnowledgeBase.id.in_(normalized))
            .where(KnowledgeBase.organization_id == organization_id)
            .where(KnowledgeBase.project_id == project_id)
            .where(KnowledgeBase.deleted_at.is_(None))
        )
    ).all()
    if set(rows) != set(normalized):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="All knowledge bases must belong to the active project.",
        )
    return normalized


def _to_read_model(agent: Agent) -> AgentRead:
    """Flatten Agent + AgentConfig into the single response shape."""
    cfg = agent.config  # 1:1 relationship — may be None on legacy rows
    return AgentRead(
        id=agent.id,
        organization_id=agent.organization_id,
        name=agent.name,
        description=agent.description,
        type=agent.type.value,
        status=agent.status.value,
        model=agent.model,
        avatar_url=agent.avatar_url,
        system_prompt=cfg.system_prompt if cfg else None,
        temperature=float(cfg.temperature) if cfg else _DEFAULT_TEMPERATURE,
        voice=cfg.voice if cfg else None,
        language=cfg.language if cfg else _DEFAULT_LANGUAGE,
        greeting=cfg.greeting if cfg else None,
        max_tokens=cfg.max_tokens if cfg else 1024,
        knowledge_base_ids=_stored_knowledge_base_ids(cfg),
        website_url=(
            cfg.config.get("website_url")
            if cfg and isinstance(cfg.config, dict)
            else None
        ),
        is_ready=agent_lifecycle.is_ready(agent),
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


def _snapshot(agent: Agent) -> dict:
    cfg = agent.config
    return {
        "name": agent.name,
        "type": agent.type.value,
        "status": agent.status.value,
        "model": agent.model,
        "description": agent.description,
        "system_prompt": cfg.system_prompt if cfg else None,
        "temperature": float(cfg.temperature) if cfg else None,
        "voice": cfg.voice if cfg else None,
        "language": cfg.language if cfg else None,
        "knowledge_base_ids": _stored_knowledge_base_ids(cfg),
    }


def _parse_enum(enum_cls, value, *, field: str):
    try:
        return enum_cls(value)
    except ValueError as e:
        valid = ", ".join(repr(m.value) for m in enum_cls)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid {field} {value!r}. Allowed: {valid}.",
        ) from e


async def _load_for_org(
    session: AsyncSession, *, agent_id: uuid.UUID, organization_id: uuid.UUID
) -> Optional[Agent]:
    """Fetch a non-deleted Agent + its config, scoped to the org."""
    q = (
        select(Agent)
        .options(selectinload(Agent.config))
        .where(Agent.id == agent_id)
        .where(Agent.organization_id == organization_id)
        .where(Agent.deleted_at.is_(None))
    )
    return await session.scalar(q)
