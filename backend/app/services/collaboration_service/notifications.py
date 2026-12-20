"""Collaboration service: notifications."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import (
    Notification,
)


from app.services.collaboration_service.common import _utcnow, _user_directory


async def notify(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    type: str,
    title: str,
    body: Optional[str] = None,
    link: Optional[str] = None,
    actor_user_id: Optional[uuid.UUID] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    commit: bool = True,
) -> Notification:
    notif = Notification(
        organization_id=org_id,
        user_id=user_id,
        type=type,
        title=title,
        body=body,
        link=link,
        actor_user_id=actor_user_id,
        resource_type=resource_type,
        resource_id=resource_id,
    )
    session.add(notif)
    if commit:
        await session.commit()
        await session.refresh(notif)
    return notif


async def list_notifications(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    unread_only: bool = False,
    limit: int = 50,
) -> dict[str, Any]:
    stmt = (
        select(Notification)
        .where(Notification.organization_id == org_id, Notification.user_id == user_id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = (await session.execute(stmt)).scalars().all()
    actor_ids = [n.actor_user_id for n in rows if n.actor_user_id]
    directory = await _user_directory(session, actor_ids)
    unread = await unread_count(session, org_id, user_id)
    return {
        "unread_count": unread,
        "notifications": [
            {
                "id": str(n.id),
                "type": n.type,
                "title": n.title,
                "body": n.body,
                "link": n.link,
                "actor": directory.get(str(n.actor_user_id))
                if n.actor_user_id
                else None,
                "resource_type": n.resource_type,
                "resource_id": n.resource_id,
                "read": n.read_at is not None,
                "created_at": n.created_at,
            }
            for n in rows
        ],
    }


async def unread_count(
    session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID
) -> int:
    return int(
        await session.scalar(
            select(func.count(Notification.id)).where(
                Notification.organization_id == org_id,
                Notification.user_id == user_id,
                Notification.read_at.is_(None),
            )
        )
        or 0
    )


async def mark_notification_read(
    session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID, notif_id: uuid.UUID
) -> bool:
    notif = await session.scalar(
        select(Notification).where(
            Notification.id == notif_id,
            Notification.organization_id == org_id,
            Notification.user_id == user_id,
        )
    )
    if notif is None:
        return False
    if notif.read_at is None:
        notif.read_at = _utcnow()
        await session.commit()
    return True


async def mark_all_read(
    session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID
) -> int:
    rows = (
        (
            await session.execute(
                select(Notification).where(
                    Notification.organization_id == org_id,
                    Notification.user_id == user_id,
                    Notification.read_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    now = _utcnow()
    for n in rows:
        n.read_at = now
    await session.commit()
    return len(rows)


# ─────────────────────────── activity feed ───────────────────────────
