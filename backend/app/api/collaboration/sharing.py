"""Resource sharing / ACL endpoints (split from routes.py)."""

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
from app.database.models.collaboration import (
    PermissionLevel,
    PrincipalType,
)
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_permission,
)
from app.schemas.collaboration import ShareRequest
from app.services import collaboration_service as collab
from app.services.audit import audit

router = APIRouter(tags=["collaboration"])


@router.post(
    "/api/collab/share",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def share_resource(
    payload: ShareRequest,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    if payload.permission not in PermissionLevel.ALL:
        raise HTTPException(status_code=422, detail="Invalid permission level.")
    if payload.principal_type not in PrincipalType.ALL:
        raise HTTPException(status_code=422, detail="Invalid principal type.")
    grant = await collab.share_resource(
        session,
        ctx.organization_id,
        ctx.user_id,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        principal_type=payload.principal_type,
        principal_id=payload.principal_id,
        permission=payload.permission,
    )
    # notify a specific user they were granted access
    if payload.principal_type == PrincipalType.USER and payload.principal_id:
        try:
            await collab.notify(
                session,
                ctx.organization_id,
                uuid.UUID(payload.principal_id),
                type="share",
                title="A resource was shared with you",
                body=f"You now have {payload.permission} access to a {payload.resource_type}.",
                link=f"/app/{payload.resource_type}s",
                actor_user_id=ctx.user_id,
                resource_type=payload.resource_type,
                resource_id=payload.resource_id,
            )
        except (ValueError, TypeError):
            pass
    await collab.log_activity(
        session,
        ctx.organization_id,
        ctx.user_id,
        action="shared",
        summary=f"Shared a {payload.resource_type} ({payload.permission})",
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
    )
    audit(
        "share",
        resource=payload.resource_type,
        resource_id=payload.resource_id,
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after={
            "principal_type": payload.principal_type,
            "permission": payload.permission,
        },
    )
    return {"id": str(grant.id), "permission": grant.permission}


@router.delete(
    "/api/collab/share/{grant_id}",
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def unshare_resource(
    grant_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    ok = await collab.unshare_resource(session, ctx.organization_id, grant_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Grant not found.")
    return {"status": "revoked", "id": str(grant_id)}


@router.get("/api/collab/permissions")
async def list_permissions(
    resource_type: str = Query(...),
    resource_id: str = Query(...),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    grants = await collab.list_permissions(
        session, ctx.organization_id, resource_type, resource_id
    )
    mine = await collab.effective_permission(
        session, ctx.organization_id, ctx.user_id, resource_type, resource_id
    )
    return {"permissions": grants, "my_permission": mine}
