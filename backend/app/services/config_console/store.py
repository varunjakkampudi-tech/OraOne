"""Storage helpers for the admin configuration console.

Each helper is a single place to read or write a table, so tests can
replace them with an in-memory store.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.admin_config_draft import AdminConfigDraft
from app.database.models.admin_config_override import AdminConfigOverride
from app.database.models.admin_config_publish_event import AdminConfigPublishEvent
from app.services.config_console.common import _uuid_or_none


async def _fetch_rows(
    session: AsyncSession, environment: str
) -> list[AdminConfigOverride]:
    """Active (published) values for one environment."""
    result = await session.execute(
        select(AdminConfigOverride).where(
            AdminConfigOverride.environment == environment
        )
    )
    return list(result.scalars().all())


async def _upsert_row(
    session: AsyncSession,
    *,
    existing: Optional[AdminConfigOverride],
    environment: str,
    name: str,
    value_encrypted: str,
    actor_id: str,
    now: datetime,
) -> None:
    if existing is None:
        session.add(
            AdminConfigOverride(
                environment=environment,
                name=name,
                value_encrypted=value_encrypted,
                updated_by=_uuid_or_none(actor_id),
                updated_at=now,
            )
        )
    else:
        existing.value_encrypted = value_encrypted
        existing.updated_by = _uuid_or_none(actor_id)
        existing.updated_at = now


async def _delete_row(session: AsyncSession, *, environment: str, name: str) -> None:
    await session.execute(
        delete(AdminConfigOverride).where(
            AdminConfigOverride.environment == environment,
            AdminConfigOverride.name == name,
        )
    )


async def _fetch_drafts(
    session: AsyncSession, environment: str
) -> list[AdminConfigDraft]:
    """Pending drafts for one environment. Never read by the running application."""
    result = await session.execute(
        select(AdminConfigDraft).where(AdminConfigDraft.environment == environment)
    )
    return list(result.scalars().all())


async def _upsert_draft(
    session: AsyncSession,
    *,
    existing: Optional[AdminConfigDraft],
    environment: str,
    name: str,
    action: str,
    value_encrypted: Optional[str],
    actor_id: str,
    now: datetime,
) -> None:
    if existing is None:
        session.add(
            AdminConfigDraft(
                environment=environment,
                name=name,
                action=action,
                value_encrypted=value_encrypted,
                updated_by=_uuid_or_none(actor_id),
                updated_at=now,
            )
        )
    else:
        existing.action = action
        existing.value_encrypted = value_encrypted
        existing.updated_by = _uuid_or_none(actor_id)
        existing.updated_at = now


async def _delete_draft(session: AsyncSession, *, environment: str, name: str) -> None:
    await session.execute(
        delete(AdminConfigDraft).where(
            AdminConfigDraft.environment == environment,
            AdminConfigDraft.name == name,
        )
    )


async def _delete_drafts(session: AsyncSession, *, environment: str) -> None:
    await session.execute(
        delete(AdminConfigDraft).where(AdminConfigDraft.environment == environment)
    )


async def _fetch_publish_events(
    session: AsyncSession, environment: str, limit: int
) -> list[AdminConfigPublishEvent]:
    result = await session.execute(
        select(AdminConfigPublishEvent)
        .where(AdminConfigPublishEvent.environment == environment)
        .order_by(AdminConfigPublishEvent.published_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


def _add_publish_event(session: AsyncSession, event: AdminConfigPublishEvent) -> None:
    session.add(event)
