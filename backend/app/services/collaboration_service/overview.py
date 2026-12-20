"""Collaboration service: overview."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import (
    Comment,
    ResourcePermission,
    Task,
    TaskStatus,
    Team,
)


from app.services.collaboration_service.activity import list_activity
from app.services.collaboration_service.notifications import unread_count


async def workspace_overview(
    session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, Any]:
    teams = int(
        await session.scalar(
            select(func.count(Team.id)).where(
                Team.organization_id == org_id, Team.deleted_at.is_(None)
            )
        )
        or 0
    )
    shared = int(
        await session.scalar(
            select(func.count(func.distinct(ResourcePermission.resource_id))).where(
                ResourcePermission.organization_id == org_id
            )
        )
        or 0
    )
    comments = int(
        await session.scalar(
            select(func.count(Comment.id)).where(
                Comment.organization_id == org_id, Comment.deleted_at.is_(None)
            )
        )
        or 0
    )
    open_tasks = int(
        await session.scalar(
            select(func.count(Task.id)).where(
                Task.organization_id == org_id,
                Task.status.in_([TaskStatus.OPEN, TaskStatus.IN_PROGRESS]),
            )
        )
        or 0
    )
    my_tasks = int(
        await session.scalar(
            select(func.count(Task.id)).where(
                Task.organization_id == org_id,
                Task.assignee_user_id == user_id,
                Task.status.in_([TaskStatus.OPEN, TaskStatus.IN_PROGRESS]),
            )
        )
        or 0
    )
    unread = await unread_count(session, org_id, user_id)
    recent = await list_activity(session, org_id, limit=8)
    return {
        "totals": {
            "teams": teams,
            "shared_resources": shared,
            "comments": comments,
            "open_tasks": open_tasks,
            "my_open_tasks": my_tasks,
            "unread_notifications": unread,
        },
        "recent_activity": recent,
    }
