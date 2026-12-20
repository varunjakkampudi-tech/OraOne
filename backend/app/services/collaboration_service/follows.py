"""Collaboration service: follows."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import (
    ResourceFollow,
)


async def follow_resource(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    resource_type: str,
    resource_id: str,
) -> bool:
    existing = await session.scalar(
        select(ResourceFollow).where(
            ResourceFollow.user_id == user_id,
            ResourceFollow.resource_type == resource_type,
            ResourceFollow.resource_id == resource_id,
        )
    )
    if existing is not None:
        return True
    session.add(
        ResourceFollow(
            organization_id=org_id,
            user_id=user_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
    )
    await session.commit()
    return True


async def unfollow_resource(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    resource_type: str,
    resource_id: str,
) -> bool:
    await session.execute(
        delete(ResourceFollow).where(
            ResourceFollow.user_id == user_id,
            ResourceFollow.resource_type == resource_type,
            ResourceFollow.resource_id == resource_id,
        )
    )
    await session.commit()
    return True


async def list_follows(
    session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID
) -> list[dict[str, Any]]:
    rows = (
        (
            await session.execute(
                select(ResourceFollow)
                .where(
                    ResourceFollow.organization_id == org_id,
                    ResourceFollow.user_id == user_id,
                )
                .order_by(ResourceFollow.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(f.id),
            "resource_type": f.resource_type,
            "resource_id": f.resource_id,
            "created_at": f.created_at,
        }
        for f in rows
    ]


async def _follower_user_ids(
    session: AsyncSession, resource_type: str, resource_id: str
) -> list[uuid.UUID]:
    return list(
        (
            await session.execute(
                select(ResourceFollow.user_id).where(
                    ResourceFollow.resource_type == resource_type,
                    ResourceFollow.resource_id == resource_id,
                )
            )
        )
        .scalars()
        .all()
    )


# ─────────────────────────── workspace overview ───────────────────────────
