"""Collaboration service: common."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.user import User


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def _user_directory(
    session: AsyncSession, user_ids: Iterable[uuid.UUID]
) -> dict[str, dict[str, Any]]:
    """Map ``user_id -> {id, name, email, avatar_url}`` for the given ids."""
    ids = [u for u in {x for x in user_ids if x is not None}]
    if not ids:
        return {}
    rows = (
        await session.execute(
            select(User.id, User.full_name, User.email, User.avatar_url).where(
                User.id.in_(ids)
            )
        )
    ).all()
    out: dict[str, dict[str, Any]] = {}
    for uid, full_name, email, avatar in rows:
        out[str(uid)] = {
            "id": str(uid),
            "name": full_name or (email.split("@")[0] if email else "Member"),
            "email": email,
            "avatar_url": avatar,
        }
    return out


# ─────────────────────────── teams ───────────────────────────
