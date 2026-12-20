"""Resource follow endpoints (split from routes.py)."""

from __future__ import annotations

from fastapi import (
    APIRouter,
    Depends,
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
from app.schemas.collaboration import FollowRequest
from app.services import collaboration_service as collab

router = APIRouter(tags=["collaboration"])


@router.get("/api/follow")
async def list_follows(
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return {
        "follows": await collab.list_follows(session, ctx.organization_id, ctx.user_id)
    }


@router.post(
    "/api/follow",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def follow_resource(
    payload: FollowRequest,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    await collab.follow_resource(
        session,
        ctx.organization_id,
        ctx.user_id,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
    )
    return {"status": "following"}


@router.delete(
    "/api/follow", dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))]
)
async def unfollow_resource(
    resource_type: str = Query(...),
    resource_id: str = Query(...),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    await collab.unfollow_resource(
        session,
        ctx.organization_id,
        ctx.user_id,
        resource_type=resource_type,
        resource_id=resource_id,
    )
    return {"status": "unfollowed"}
