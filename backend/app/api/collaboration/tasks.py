"""Task assignment endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.permissions import Permission
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_permission,
)
from app.schemas.collaboration import (
    TaskCreateRequest,
    TaskUpdateRequest,
)
from app.services import collaboration_service as collab

router = APIRouter(tags=["collaboration"])


@router.get("/api/tasks")
async def list_tasks(
    mine: bool = Query(False),
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=200),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return {
        "tasks": await collab.list_tasks(
            session,
            ctx.organization_id,
            assignee_user_id=ctx.user_id if mine else None,
            status=status_filter,
            limit=limit,
        )
    }


@router.post(
    "/api/tasks",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def create_task(
    payload: TaskCreateRequest,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    task = await collab.create_task(
        session,
        ctx.organization_id,
        ctx.user_id,
        title=payload.title,
        description=payload.description,
        assignee_user_id=payload.assignee_user_id,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        comment_id=payload.comment_id,
        due_at=payload.due_at,
    )
    return {"id": str(task.id), "status": "created"}


@router.put(
    "/api/tasks/{task_id}",
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def update_task(
    task_id: uuid.UUID,
    payload: TaskUpdateRequest,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    task = await collab.update_task(
        session, ctx.organization_id, task_id, **payload.model_dump(exclude_none=True)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    return {"id": str(task.id), "status": task.status}
