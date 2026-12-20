"""Threaded comments and reactions endpoints (split from routes.py)."""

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
    CommentCreateRequest,
    CommentResolveRequest,
    ReactionRequest,
)
from app.services import collaboration_service as collab

router = APIRouter(tags=["collaboration"])


@router.get("/api/collab/comments")
async def list_comments(
    resource_type: str = Query(...),
    resource_id: str = Query(...),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return {
        "comments": await collab.list_comments(
            session, ctx.organization_id, resource_type, resource_id
        )
    }


@router.post(
    "/api/collab/comments",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def create_comment(
    payload: CommentCreateRequest,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    comment = await collab.create_comment(
        session,
        ctx.organization_id,
        ctx.user_id,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        body=payload.body,
        parent_comment_id=payload.parent_comment_id,
        mention_user_ids=payload.mention_user_ids,
    )
    return {"id": str(comment.id), "status": "created"}


@router.post(
    "/api/collab/comments/{comment_id}/resolve",
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def resolve_comment(
    comment_id: uuid.UUID,
    payload: CommentResolveRequest,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    comment = await collab.resolve_comment(
        session, ctx.organization_id, comment_id, payload.resolved
    )
    if comment is None:
        raise HTTPException(status_code=404, detail="Comment not found.")
    return {"id": str(comment.id), "resolved": comment.resolved}


@router.get("/api/collab/reactions")
async def list_reactions(
    resource_type: str = Query(...),
    resource_id: str = Query(...),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return {
        "reactions": await collab.list_reactions(
            session, ctx.organization_id, resource_type, resource_id
        )
    }


@router.post(
    "/api/collab/reactions",
    dependencies=[Depends(require_permission(Permission.COLLAB_WRITE))],
)
async def toggle_reaction(
    payload: ReactionRequest,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await collab.toggle_reaction(
        session,
        ctx.organization_id,
        ctx.user_id,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        emoji=payload.emoji,
    )
