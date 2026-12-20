"""Collaboration catalogues, member directory and workspace overview endpoints (split from routes.py)."""

from __future__ import annotations

from fastapi import (
    APIRouter,
    Depends,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.collaboration import (
    PermissionLevel,
    PrincipalType,
    ResourceType,
)
from app.database.models.organization_member import (
    MemberStatus,
    OrganizationMember,
)
from app.database.models.user import User
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)
from app.services import collaboration_service as collab

router = APIRouter(tags=["collaboration"])


@router.get("/api/collab/meta")
async def collab_meta(
    ctx: OrgContext = Depends(get_current_organization),
) -> dict:
    """Static catalogues used by the collaboration UI."""
    return {
        "resource_types": list(ResourceType.ALL),
        "permission_levels": list(PermissionLevel.ALL),
        "principal_types": list(PrincipalType.ALL),
        "emojis": ["👍", "👎", "❤️", "🎉", "🚀", "👀"],
    }


@router.get("/api/collab/members")
async def list_org_members(
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """All active org members — for mention pickers and share dialogs."""
    rows = (
        await session.execute(
            select(
                User.id,
                User.full_name,
                User.email,
                User.avatar_url,
                OrganizationMember.role,
            )
            .join(OrganizationMember, OrganizationMember.user_id == User.id)
            .where(
                OrganizationMember.organization_id == ctx.organization_id,
                OrganizationMember.status == MemberStatus.active,
            )
            .order_by(User.full_name.asc().nullslast())
        )
    ).all()
    return {
        "members": [
            {
                "user_id": str(uid),
                "name": full_name or (email.split("@")[0] if email else "Member"),
                "email": email,
                "avatar_url": avatar,
                "role": role.value if hasattr(role, "value") else role,
            }
            for uid, full_name, email, avatar, role in rows
        ]
    }


@router.get("/api/collab/workspace")
async def workspace_overview(
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await collab.workspace_overview(session, ctx.organization_id, ctx.user_id)
