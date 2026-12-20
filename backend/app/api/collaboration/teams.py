"""Team CRUD and membership endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.permissions import Permission
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    require_permission,
)
from app.schemas.collaboration import (
    TeamCreateRequest,
    TeamMemberAddRequest,
    TeamUpdateRequest,
)
from app.services import collaboration_service as collab
from app.services.audit import audit

router = APIRouter(tags=["collaboration"])


@router.get("/api/teams")
async def list_teams(
    ctx: OrgContext = Depends(require_permission(Permission.TEAM_READ)),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return {"teams": await collab.list_teams(session, ctx.organization_id)}


@router.post("/api/teams", status_code=status.HTTP_201_CREATED)
async def create_team(
    payload: TeamCreateRequest,
    ctx: OrgContext = Depends(require_permission(Permission.TEAM_MANAGE)),
    session: AsyncSession = Depends(get_db),
) -> dict:
    team = await collab.create_team(
        session,
        ctx.organization_id,
        ctx.user_id,
        name=payload.name,
        description=payload.description,
        color=payload.color,
        icon=payload.icon,
    )
    await collab.log_activity(
        session,
        ctx.organization_id,
        ctx.user_id,
        action="team_created",
        summary=f"Created team '{team.name}'",
        resource_type="team",
        resource_id=str(team.id),
    )
    audit(
        "create",
        resource="team",
        resource_id=str(team.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after={"name": team.name},
    )
    created = await collab.get_team(session, ctx.organization_id, team.id)
    if created is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    return created


@router.get("/api/teams/{team_id}")
async def get_team(
    team_id: uuid.UUID,
    ctx: OrgContext = Depends(require_permission(Permission.TEAM_READ)),
    session: AsyncSession = Depends(get_db),
) -> dict:
    team = await collab.get_team(session, ctx.organization_id, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    return team


@router.put("/api/teams/{team_id}")
async def update_team(
    team_id: uuid.UUID,
    payload: TeamUpdateRequest,
    ctx: OrgContext = Depends(require_permission(Permission.TEAM_MANAGE)),
    session: AsyncSession = Depends(get_db),
) -> dict:
    team = await collab.update_team(
        session, ctx.organization_id, team_id, **payload.model_dump(exclude_none=True)
    )
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    updated = await collab.get_team(session, ctx.organization_id, team_id)
    if updated is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    return updated


@router.delete("/api/teams/{team_id}")
async def delete_team(
    team_id: uuid.UUID,
    ctx: OrgContext = Depends(require_permission(Permission.TEAM_MANAGE)),
    session: AsyncSession = Depends(get_db),
) -> dict:
    ok = await collab.delete_team(session, ctx.organization_id, team_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Team not found.")
    audit(
        "delete",
        resource="team",
        resource_id=str(team_id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
    )
    return {"status": "deleted", "id": str(team_id)}


@router.post("/api/teams/{team_id}/members", status_code=status.HTTP_201_CREATED)
async def add_team_member(
    team_id: uuid.UUID,
    payload: TeamMemberAddRequest,
    ctx: OrgContext = Depends(require_permission(Permission.TEAM_MANAGE)),
    session: AsyncSession = Depends(get_db),
) -> dict:
    member = await collab.add_team_member(
        session, ctx.organization_id, team_id, payload.user_id, payload.role
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    with_member = await collab.get_team(session, ctx.organization_id, team_id)
    if with_member is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    return with_member


@router.delete("/api/teams/{team_id}/members/{member_id}")
async def remove_team_member(
    team_id: uuid.UUID,
    member_id: uuid.UUID,
    ctx: OrgContext = Depends(require_permission(Permission.TEAM_MANAGE)),
    session: AsyncSession = Depends(get_db),
) -> dict:
    ok = await collab.remove_team_member(
        session, ctx.organization_id, team_id, member_id
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Member not found.")
    return {"status": "removed", "id": str(member_id)}
