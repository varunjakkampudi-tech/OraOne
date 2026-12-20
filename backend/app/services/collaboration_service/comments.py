"""Collaboration service: comments."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import (
    Comment,
    Mention,
    Notification,
    NotificationType,
    Reaction,
)


from app.services.collaboration_service.activity import log_activity
from app.services.collaboration_service.common import _user_directory
from app.services.collaboration_service.follows import _follower_user_ids


async def list_comments(
    session: AsyncSession, org_id: uuid.UUID, resource_type: str, resource_id: str
) -> list[dict[str, Any]]:
    comments = (
        (
            await session.execute(
                select(Comment)
                .where(
                    Comment.organization_id == org_id,
                    Comment.resource_type == resource_type,
                    Comment.resource_id == resource_id,
                    Comment.deleted_at.is_(None),
                )
                .order_by(Comment.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    directory = await _user_directory(session, [c.user_id for c in comments])

    def _ser(c: Comment) -> dict[str, Any]:
        return {
            "id": str(c.id),
            "parent_comment_id": str(c.parent_comment_id)
            if c.parent_comment_id
            else None,
            "user": directory.get(str(c.user_id)),
            "body": c.body,
            "resolved": c.resolved,
            "mentions": c.mentions or [],
            "created_at": c.created_at,
            "replies": [],
        }

    by_id = {str(c.id): _ser(c) for c in comments}
    roots: list[dict[str, Any]] = []
    for c in comments:
        node = by_id[str(c.id)]
        parent = by_id.get(str(c.parent_comment_id)) if c.parent_comment_id else None
        if parent is not None:
            parent["replies"].append(node)
        else:
            roots.append(node)
    return roots


async def create_comment(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    resource_type: str,
    resource_id: str,
    body: str,
    parent_comment_id: Optional[uuid.UUID] = None,
    mention_user_ids: Optional[list[str]] = None,
) -> Comment:
    mention_user_ids = mention_user_ids or []
    comment = Comment(
        organization_id=org_id,
        resource_type=resource_type,
        resource_id=resource_id,
        parent_comment_id=parent_comment_id,
        user_id=user_id,
        body=body,
        mentions=mention_user_ids,
    )
    session.add(comment)
    await session.flush()

    actor = await _user_directory(session, [user_id])
    actor_name = (actor.get(str(user_id)) or {}).get("name", "Someone")
    link = f"/app/{resource_type}s"

    for raw in mention_user_ids:
        try:
            muid = uuid.UUID(str(raw))
        except (ValueError, TypeError):
            continue
        if muid == user_id:
            continue
        session.add(
            Mention(
                comment_id=comment.id, organization_id=org_id, mentioned_user_id=muid
            )
        )
        session.add(
            Notification(
                organization_id=org_id,
                user_id=muid,
                type=NotificationType.MENTION,
                title=f"{actor_name} mentioned you",
                body=body[:280],
                link=link,
                actor_user_id=user_id,
                resource_type=resource_type,
                resource_id=resource_id,
            )
        )

    # notify followers of the resource (except the author + already-mentioned)
    follower_ids = await _follower_user_ids(session, resource_type, resource_id)
    notified = {str(user_id)} | {str(m) for m in mention_user_ids}
    for fid in follower_ids:
        if str(fid) in notified:
            continue
        session.add(
            Notification(
                organization_id=org_id,
                user_id=fid,
                type=NotificationType.COMMENT,
                title=f"{actor_name} commented",
                body=body[:280],
                link=link,
                actor_user_id=user_id,
                resource_type=resource_type,
                resource_id=resource_id,
            )
        )

    await log_activity(
        session,
        org_id,
        user_id,
        action="commented",
        summary=f"{actor_name} commented on a {resource_type}",
        resource_type=resource_type,
        resource_id=resource_id,
        commit=False,
    )
    await session.commit()
    await session.refresh(comment)
    return comment


async def resolve_comment(
    session: AsyncSession, org_id: uuid.UUID, comment_id: uuid.UUID, resolved: bool
) -> Optional[Comment]:
    comment = await session.scalar(
        select(Comment).where(
            Comment.id == comment_id,
            Comment.organization_id == org_id,
            Comment.deleted_at.is_(None),
        )
    )
    if comment is None:
        return None
    comment.resolved = resolved
    await session.commit()
    await session.refresh(comment)
    return comment


async def toggle_reaction(
    session: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    resource_type: str,
    resource_id: str,
    emoji: str,
) -> dict[str, Any]:
    existing = await session.scalar(
        select(Reaction).where(
            Reaction.organization_id == org_id,
            Reaction.resource_type == resource_type,
            Reaction.resource_id == resource_id,
            Reaction.user_id == user_id,
            Reaction.emoji == emoji,
        )
    )
    if existing is not None:
        await session.delete(existing)
        await session.commit()
        active = False
    else:
        session.add(
            Reaction(
                organization_id=org_id,
                resource_type=resource_type,
                resource_id=resource_id,
                user_id=user_id,
                emoji=emoji,
            )
        )
        await session.commit()
        active = True
    counts = await list_reactions(session, org_id, resource_type, resource_id)
    return {"active": active, "reactions": counts}


async def list_reactions(
    session: AsyncSession, org_id: uuid.UUID, resource_type: str, resource_id: str
) -> dict[str, int]:
    rows = (
        await session.execute(
            select(Reaction.emoji, func.count(Reaction.id))
            .where(
                Reaction.organization_id == org_id,
                Reaction.resource_type == resource_type,
                Reaction.resource_id == resource_id,
            )
            .group_by(Reaction.emoji)
        )
    ).all()
    return {emoji: int(n) for emoji, n in rows}


# ─────────────────────────── notifications ───────────────────────────
