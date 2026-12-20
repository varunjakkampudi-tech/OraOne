"""Collaboration service: sharing."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import and_, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import (
    PermissionLevel,
    PrincipalType,
    ResourcePermission,
    Team,
)


from app.services.collaboration_service.common import _user_directory
from app.services.collaboration_service.teams import _team_ids_for_user


async def share_resource(
    session: AsyncSession,
    org_id: uuid.UUID,
    granted_by: uuid.UUID,
    *,
    resource_type: str,
    resource_id: str,
    principal_type: str,
    principal_id: Optional[str],
    permission: str,
) -> ResourcePermission:
    if principal_type == PrincipalType.ORGANIZATION:
        principal_id = None
    grant = await session.scalar(
        select(ResourcePermission).where(
            ResourcePermission.organization_id == org_id,
            ResourcePermission.resource_type == resource_type,
            ResourcePermission.resource_id == resource_id,
            ResourcePermission.principal_type == principal_type,
            ResourcePermission.principal_id.is_(None)
            if principal_id is None
            else ResourcePermission.principal_id == principal_id,
        )
    )
    if grant is not None:
        grant.permission = permission
        grant.granted_by_user_id = granted_by
    else:
        grant = ResourcePermission(
            organization_id=org_id,
            resource_type=resource_type,
            resource_id=resource_id,
            principal_type=principal_type,
            principal_id=principal_id,
            permission=permission,
            granted_by_user_id=granted_by,
        )
        session.add(grant)
    await session.commit()
    await session.refresh(grant)
    return grant


async def unshare_resource(
    session: AsyncSession, org_id: uuid.UUID, grant_id: uuid.UUID
) -> bool:
    grant = await session.scalar(
        select(ResourcePermission).where(
            ResourcePermission.id == grant_id,
            ResourcePermission.organization_id == org_id,
        )
    )
    if grant is None:
        return False
    await session.delete(grant)
    await session.commit()
    return True


async def list_permissions(
    session: AsyncSession, org_id: uuid.UUID, resource_type: str, resource_id: str
) -> list[dict[str, Any]]:
    grants = (
        (
            await session.execute(
                select(ResourcePermission)
                .where(
                    ResourcePermission.organization_id == org_id,
                    ResourcePermission.resource_type == resource_type,
                    ResourcePermission.resource_id == resource_id,
                )
                .order_by(ResourcePermission.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    user_ids = [
        uuid.UUID(g.principal_id)
        for g in grants
        if g.principal_type == PrincipalType.USER and g.principal_id
    ]
    directory = await _user_directory(session, user_ids)
    team_ids = [
        uuid.UUID(g.principal_id)
        for g in grants
        if g.principal_type == PrincipalType.TEAM and g.principal_id
    ]
    team_names: dict[uuid.UUID, str] = {
        row[0]: row[1]
        for row in (
            await session.execute(
                select(Team.id, Team.name).where(
                    Team.id.in_(team_ids) if team_ids else false()
                )
            )
        ).all()
    }
    out: list[dict[str, Any]] = []
    for g in grants:
        label = "Entire organization"
        if g.principal_type == PrincipalType.USER and g.principal_id:
            label = (directory.get(g.principal_id) or {}).get("name", "Member")
        elif g.principal_type == PrincipalType.TEAM and g.principal_id:
            try:
                label = team_names.get(uuid.UUID(g.principal_id), "Team")
            except (ValueError, TypeError):
                label = "Team"
        out.append(
            {
                "id": str(g.id),
                "resource_type": g.resource_type,
                "resource_id": g.resource_id,
                "principal_type": g.principal_type,
                "principal_id": g.principal_id,
                "principal_label": label,
                "permission": g.permission,
                "created_at": g.created_at,
            }
        )
    return out


async def effective_permission(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    resource_type: str,
    resource_id: str,
) -> Optional[str]:
    """Highest permission level a user has on a resource (None if no access)."""
    team_ids = await _team_ids_for_user(session, user_id)
    conds = [
        and_(
            ResourcePermission.principal_type == PrincipalType.USER,
            ResourcePermission.principal_id == str(user_id),
        ),
        ResourcePermission.principal_type == PrincipalType.ORGANIZATION,
    ]
    if team_ids:
        conds.append(
            and_(
                ResourcePermission.principal_type == PrincipalType.TEAM,
                ResourcePermission.principal_id.in_(team_ids),
            )
        )
    grants = (
        (
            await session.execute(
                select(ResourcePermission.permission).where(
                    ResourcePermission.organization_id == org_id,
                    ResourcePermission.resource_type == resource_type,
                    ResourcePermission.resource_id == resource_id,
                    or_(*conds),
                )
            )
        )
        .scalars()
        .all()
    )
    if not grants:
        return None
    return max(grants, key=lambda p: PermissionLevel.RANK.get(p, 0))


# ─────────────────────────── comments + reactions ───────────────────────────
