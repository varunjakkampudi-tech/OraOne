"""Collaboration service: tasks."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import (
    NotificationType,
    Task,
    TaskStatus,
)


from app.services.collaboration_service.common import _utcnow, _user_directory
from app.services.collaboration_service.notifications import notify


async def create_task(
    session: AsyncSession,
    org_id: uuid.UUID,
    created_by: uuid.UUID,
    *,
    title: str,
    description: Optional[str] = None,
    assignee_user_id: Optional[uuid.UUID] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    comment_id: Optional[uuid.UUID] = None,
    due_at: Optional[datetime] = None,
) -> Task:
    task = Task(
        organization_id=org_id,
        title=title,
        description=description,
        assignee_user_id=assignee_user_id,
        created_by_user_id=created_by,
        resource_type=resource_type,
        resource_id=resource_id,
        comment_id=comment_id,
        due_at=due_at,
    )
    session.add(task)
    await session.flush()
    if assignee_user_id and assignee_user_id != created_by:
        actor = await _user_directory(session, [created_by])
        actor_name = (actor.get(str(created_by)) or {}).get("name", "Someone")
        await notify(
            session,
            org_id,
            assignee_user_id,
            type=NotificationType.TASK_ASSIGNED,
            title=f"{actor_name} assigned you a task",
            body=title,
            link="/app/tasks",
            actor_user_id=created_by,
            resource_type=resource_type,
            resource_id=resource_id,
            commit=False,
        )
    await session.commit()
    await session.refresh(task)
    return task


async def list_tasks(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    assignee_user_id: Optional[uuid.UUID] = None,
    status: Optional[str] = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    stmt = (
        select(Task)
        .where(Task.organization_id == org_id)
        .order_by(Task.created_at.desc())
        .limit(limit)
    )
    if assignee_user_id:
        stmt = stmt.where(Task.assignee_user_id == assignee_user_id)
    if status:
        stmt = stmt.where(Task.status == status)
    rows = (await session.execute(stmt)).scalars().all()
    ids = [t.assignee_user_id for t in rows if t.assignee_user_id] + [
        t.created_by_user_id for t in rows if t.created_by_user_id
    ]
    directory = await _user_directory(session, ids)
    return [
        {
            "id": str(t.id),
            "title": t.title,
            "description": t.description,
            "status": t.status,
            "assignee": directory.get(str(t.assignee_user_id))
            if t.assignee_user_id
            else None,
            "created_by": directory.get(str(t.created_by_user_id))
            if t.created_by_user_id
            else None,
            "resource_type": t.resource_type,
            "resource_id": t.resource_id,
            "due_at": t.due_at,
            "completed_at": t.completed_at,
            "created_at": t.created_at,
        }
        for t in rows
    ]


async def update_task(
    session: AsyncSession, org_id: uuid.UUID, task_id: uuid.UUID, **fields: Any
) -> Optional[Task]:
    task = await session.scalar(
        select(Task).where(Task.id == task_id, Task.organization_id == org_id)
    )
    if task is None:
        return None
    if "title" in fields and fields["title"]:
        task.title = fields["title"]
    if "description" in fields and fields["description"] is not None:
        task.description = fields["description"]
    if fields.get("assignee_user_id") is not None:
        task.assignee_user_id = fields["assignee_user_id"]
    if "status" in fields and fields["status"] in TaskStatus.ALL:
        task.status = fields["status"]
        if fields["status"] == TaskStatus.DONE:
            task.completed_at = _utcnow()
        else:
            task.completed_at = None
    await session.commit()
    await session.refresh(task)
    return task


# ─────────────────────────── follows ───────────────────────────
