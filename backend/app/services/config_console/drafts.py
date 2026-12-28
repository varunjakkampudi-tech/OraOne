"""Draft writes for the admin configuration console.

Saving a change writes a draft (encrypted, per environment). A draft never
changes the active configuration or the running application.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config_registry import BY_NAME, ENVIRONMENTS, ConfigKey
from app.core.crypto import encrypt
from app.services.audit import flush_pending
from app.services.config_console import store
from app.services.config_console.common import (
    AuditContext,
    ConfigConsoleError,
    _validate_value,
    log,
)
from app.services.config_console.guards import _audit_draft, _check_target, _reject


async def save_draft(
    session: AsyncSession,
    *,
    ctx: AuditContext,
    environment: str,
    name: str,
    value: Optional[str],
    confirm: Optional[str],
    reason: Optional[str],
) -> dict[str, Any]:
    """Save a draft for one key. ``value=None`` drafts a removal of the active value."""
    key, clean_reason = _check_target(
        ctx, environment=environment, name=name, confirm=confirm, reason=reason
    )
    clean_value: Optional[str] = None
    if value is not None:
        try:
            clean_value = _validate_value(value, key=key, environment=environment)
        except ConfigConsoleError as exc:
            raise _reject(
                ctx,
                environment=environment,
                name=name,
                status=exc.status,
                code="invalid_value",
                message=exc.message,
            ) from exc

    active = {row.name: row for row in await store._fetch_rows(session, environment)}
    drafts = {
        draft.name: draft for draft in await store._fetch_drafts(session, environment)
    }
    existing_draft = drafts.get(name)

    if clean_value is None:
        if name not in active:
            # Nothing is active, so there is nothing to remove. Drop a pending draft for it.
            if existing_draft is not None:
                await store._delete_draft(session, environment=environment, name=name)
                await session.commit()
            _audit_draft(
                ctx,
                key,
                environment,
                action="draft_save",
                change="clear",
                reason=clean_reason,
                outcome="no_change",
            )
            await flush_pending(session)
            return {
                "name": name,
                "environment": environment,
                "status": "unchanged",
                "active": False,
                "publish_required": False,
                "restart_required": False,
            }
        action = "clear"
        encrypted: Optional[str] = None
    else:
        try:
            encrypted = encrypt(clean_value)
        except RuntimeError as exc:
            raise ConfigConsoleError(
                503, "The encryption key is not configured on this server."
            ) from exc
        action = "set"

    await store._upsert_draft(
        session,
        existing=existing_draft,
        environment=environment,
        name=name,
        action=action,
        value_encrypted=encrypted,
        actor_id=ctx.actor_id,
        now=datetime.now(timezone.utc),
    )
    await session.commit()
    _audit_draft(
        ctx,
        key,
        environment,
        action="draft_save",
        change=action,
        reason=clean_reason,
        outcome="drafted",
    )
    await flush_pending(session)
    log.info(
        "config console: draft %s %s:%s by %s", action, environment, name, ctx.actor_id
    )
    return {
        "name": name,
        "environment": environment,
        "status": "draft_saved" if action == "set" else "draft_removal_saved",
        "active": False,
        "publish_required": True,
        "restart_required": False,
    }


async def discard_draft(
    session: AsyncSession, *, ctx: AuditContext, environment: str, name: str
) -> dict[str, Any]:
    """Delete one pending draft. The active value is not changed."""
    if environment not in ENVIRONMENTS:
        raise _reject(
            ctx,
            environment=environment,
            name=name,
            status=400,
            code="bad_environment",
            message="Environment must be local or production.",
        )
    key: Optional[ConfigKey] = BY_NAME.get(name)
    drafts = {draft.name for draft in await store._fetch_drafts(session, environment)}
    if key is None or name not in drafts:
        raise _reject(
            ctx,
            environment=environment,
            name=name,
            status=404,
            code="no_draft",
            message="There is no draft for this key.",
        )
    await store._delete_draft(session, environment=environment, name=name)
    await session.commit()
    _audit_draft(
        ctx,
        key,
        environment,
        action="draft_discard",
        change=None,
        reason=None,
        outcome="discarded",
    )
    await flush_pending(session)
    return {
        "name": name,
        "environment": environment,
        "status": "discarded",
        "active": False,
        "restart_required": False,
    }
