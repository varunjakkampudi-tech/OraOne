"""Notifications and activity-feed endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.permissions import Permission
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_permission,
)
from app.services import collaboration_service as collab

router = APIRouter(tags=["collaboration"])


@router.get("/api/notifications")
async def list_notifications(
    unread_only: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await collab.list_notifications(
        session, ctx.organization_id, ctx.user_id, unread_only=unread_only, limit=limit
    )


@router.put(
    "/api/notifications/{notif_id}/read",
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def mark_notification_read(
    notif_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    ok = await collab.mark_notification_read(
        session, ctx.organization_id, ctx.user_id, notif_id
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Notification not found.")
    return {"status": "read", "id": str(notif_id)}


@router.post(
    "/api/notifications/read-all",
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def mark_all_read(
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    n = await collab.mark_all_read(session, ctx.organization_id, ctx.user_id)
    return {"status": "ok", "marked": n}


@router.get("/api/activity")
async def list_activity(
    limit: int = Query(50, ge=1, le=200),
    resource_type: str | None = Query(None),
    resource_id: str | None = Query(None),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return {
        "activity": await collab.list_activity(
            session,
            ctx.organization_id,
            limit=limit,
            resource_type=resource_type,
            resource_id=resource_id,
        )
    }
