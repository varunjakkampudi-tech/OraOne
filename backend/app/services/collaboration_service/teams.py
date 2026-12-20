"""Collaboration service: teams."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import (
    Team,
    TeamMember,
    TeamRole,
)


from app.services.collaboration_service.common import _utcnow, _user_directory


async def list_teams(session: AsyncSession, org_id: uuid.UUID) -> list[dict[str, Any]]:
    teams = (
        (
            await session.execute(
                select(Team)
                .where(Team.organization_id == org_id, Team.deleted_at.is_(None))
                .order_by(Team.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    counts: dict[uuid.UUID, int] = {
        row[0]: row[1]
        for row in (
            await session.execute(
                select(TeamMember.team_id, func.count(TeamMember.id))
                .where(
                    TeamMember.team_id.in_([t.id for t in teams]) if teams else false()
                )
                .group_by(TeamMember.team_id)
            )
        ).all()
    }
    return [
        {
            "id": str(t.id),
            "name": t.name,
            "description": t.description,
            "color": t.color,
            "icon": t.icon,
            "member_count": int(counts.get(t.id, 0)),
            "created_at": t.created_at,
        }
        for t in teams
    ]


async def create_team(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    name: str,
    description: Optional[str] = None,
    color: Optional[str] = None,
    icon: Optional[str] = None,
) -> Team:
    team = Team(
        organization_id=org_id,
        name=name,
        description=description,
        color=color,
        icon=icon,
        created_by_user_id=user_id,
    )
    session.add(team)
    await session.flush()
    # creator becomes the team lead
    session.add(
        TeamMember(
            team_id=team.id, user_id=user_id, role=TeamRole.LEAD, joined_at=_utcnow()
        )
    )
    await session.commit()
    await session.refresh(team)
    return team


async def get_team(
    session: AsyncSession, org_id: uuid.UUID, team_id: uuid.UUID
) -> Optional[dict[str, Any]]:
    team = await session.scalar(
        select(Team).where(
            Team.id == team_id,
            Team.organization_id == org_id,
            Team.deleted_at.is_(None),
        )
    )
    if team is None:
        return None
    members = (
        (
            await session.execute(
                select(TeamMember)
                .where(TeamMember.team_id == team_id)
                .order_by(TeamMember.joined_at.asc())
            )
        )
        .scalars()
        .all()
    )
    directory = await _user_directory(session, [m.user_id for m in members])
    return {
        "id": str(team.id),
        "name": team.name,
        "description": team.description,
        "color": team.color,
        "icon": team.icon,
        "created_at": team.created_at,
        "members": [
            {
                "id": str(m.id),
                "user_id": str(m.user_id),
                "role": m.role,
                "joined_at": m.joined_at,
                "user": directory.get(str(m.user_id)),
            }
            for m in members
        ],
    }


async def update_team(
    session: AsyncSession, org_id: uuid.UUID, team_id: uuid.UUID, **fields: Any
) -> Optional[Team]:
    team = await session.scalar(
        select(Team).where(
            Team.id == team_id,
            Team.organization_id == org_id,
            Team.deleted_at.is_(None),
        )
    )
    if team is None:
        return None
    for key in ("name", "description", "color", "icon"):
        if key in fields and fields[key] is not None:
            setattr(team, key, fields[key])
    await session.commit()
    await session.refresh(team)
    return team


async def delete_team(
    session: AsyncSession, org_id: uuid.UUID, team_id: uuid.UUID
) -> bool:
    team = await session.scalar(
        select(Team).where(
            Team.id == team_id,
            Team.organization_id == org_id,
            Team.deleted_at.is_(None),
        )
    )
    if team is None:
        return False
    team.deleted_at = _utcnow()
    await session.commit()
    return True


async def add_team_member(
    session: AsyncSession,
    org_id: uuid.UUID,
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str = TeamRole.CONTRIBUTOR,
) -> Optional[TeamMember]:
    team = await session.scalar(
        select(Team).where(
            Team.id == team_id,
            Team.organization_id == org_id,
            Team.deleted_at.is_(None),
        )
    )
    if team is None:
        return None
    existing = await session.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id, TeamMember.user_id == user_id
        )
    )
    if existing is not None:
        existing.role = role
        await session.commit()
        await session.refresh(existing)
        return existing
    member = TeamMember(
        team_id=team_id, user_id=user_id, role=role, joined_at=_utcnow()
    )
    session.add(member)
    await session.commit()
    await session.refresh(member)
    return member


async def remove_team_member(
    session: AsyncSession, org_id: uuid.UUID, team_id: uuid.UUID, member_id: uuid.UUID
) -> bool:
    member = await session.scalar(
        select(TeamMember)
        .join(Team, Team.id == TeamMember.team_id)
        .where(
            TeamMember.id == member_id,
            TeamMember.team_id == team_id,
            Team.organization_id == org_id,
        )
    )
    if member is None:
        return False
    await session.delete(member)
    await session.commit()
    return True


async def _team_ids_for_user(session: AsyncSession, user_id: uuid.UUID) -> list[str]:
    rows = (
        (
            await session.execute(
                select(TeamMember.team_id).where(TeamMember.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )
    return [str(t) for t in rows]


# ─────────────────────────── sharing / ACL ───────────────────────────
