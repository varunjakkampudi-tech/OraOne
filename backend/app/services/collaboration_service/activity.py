"""Collaboration service: activity."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import (
    ActivityEvent,
)


from app.services.collaboration_service.common import _user_directory


async def log_activity(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: Optional[uuid.UUID],
    *,
    action: str,
    summary: str,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    meta: Optional[dict[str, Any]] = None,
    commit: bool = True,
) -> ActivityEvent:
    event = ActivityEvent(
        organization_id=org_id,
        user_id=user_id,
        action=action,
        summary=summary,
        resource_type=resource_type,
        resource_id=resource_id,
        meta=meta or {},
    )
    session.add(event)
    if commit:
        await session.commit()
        await session.refresh(event)
    return event


async def list_activity(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    limit: int = 50,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(ActivityEvent)
        .where(ActivityEvent.organization_id == org_id)
        .order_by(ActivityEvent.created_at.desc())
        .limit(limit)
    )
    if resource_type:
        stmt = stmt.where(ActivityEvent.resource_type == resource_type)
    if resource_id:
        stmt = stmt.where(ActivityEvent.resource_id == resource_id)
    rows = (await session.execute(stmt)).scalars().all()
    directory = await _user_directory(session, [e.user_id for e in rows if e.user_id])
    return [
        {
            "id": str(e.id),
            "action": e.action,
            "summary": e.summary,
            "resource_type": e.resource_type,
            "resource_id": e.resource_id,
            "actor": directory.get(str(e.user_id)) if e.user_id else None,
            "meta": e.meta or {},
            "created_at": e.created_at,
        }
        for e in rows
    ]


# ─────────────────────────── tasks ───────────────────────────
