"""Guarded publish and reload for the admin configuration console.

Publishing needs the environment name typed in ``confirm``, a reason of
10 to 500 characters, and the list of draft keys the caller reviewed. It
copies every draft into the active store in one transaction, then deletes
the drafts and records a publish event with key names and change types.
Changes take effect after a restart.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import config_overrides
from app.core.config_registry import BY_NAME, ENVIRONMENTS
from app.database.models.admin_config_publish_event import AdminConfigPublishEvent
from app.services.audit import audit, flush_pending
from app.services.config_console import store
from app.services.config_console.common import (
    AUDIT_RESOURCE,
    MAX_REASON_LENGTH,
    MIN_REASON_LENGTH,
    PLATFORM_ORG,
    AuditContext,
    ConfigConsoleError,
    _decrypt_value,
    _uuid_or_none,
    current_environment,
    log,
)
from app.services.config_console.guards import _reject


async def publish_drafts(
    session: AsyncSession,
    *,
    ctx: AuditContext,
    environment: str,
    confirm: Optional[str],
    reason: Optional[str],
    reviewed: list[str],
) -> dict[str, Any]:
    """Copy every draft for one environment into the active store, in one transaction."""
    clean_reason = (reason or "").strip()

    def refuse(status: int, code: str, message: str) -> ConfigConsoleError:
        return _reject(
            ctx,
            environment=environment,
            name="publish",
            status=status,
            code=code,
            message=message,
        )

    if environment not in ENVIRONMENTS:
        raise refuse(400, "bad_environment", "Environment must be local or production.")
    if confirm != environment:
        raise refuse(
            400, "confirm_mismatch", f"Type {environment} in the confirm field."
        )
    if len(clean_reason) < MIN_REASON_LENGTH or len(clean_reason) > MAX_REASON_LENGTH:
        raise refuse(
            400,
            "reason_length",
            f"Give a reason of {MIN_REASON_LENGTH} to {MAX_REASON_LENGTH} characters.",
        )

    drafts = sorted(
        await store._fetch_drafts(session, environment), key=lambda d: d.name
    )
    if not drafts:
        raise refuse(409, "no_drafts", "There are no draft changes to publish.")
    if sorted(set(reviewed)) != [draft.name for draft in drafts]:
        raise refuse(
            409,
            "drafts_changed",
            "The drafts changed since you reviewed them. Review the diff again before publishing.",
        )

    # Check every draft before writing anything. One bad draft stops the whole publish.
    for draft in drafts:
        key = BY_NAME.get(draft.name)
        if (
            key is None
            or not key.console_managed
            or environment not in key.environments
        ):
            raise refuse(
                400,
                "draft_not_applicable",
                "A draft is for a key that cannot be set here. Discard it, then publish again.",
            )
        if draft.action == "set" and _decrypt_value(draft.value_encrypted) is None:
            raise refuse(
                503,
                "draft_unreadable",
                "A draft cannot be read with the current encryption key. Discard it and save it again.",
            )

    active = {row.name: row for row in await store._fetch_rows(session, environment)}
    now = datetime.now(timezone.utc)
    changes: list[dict[str, str]] = []
    for draft in drafts:
        if draft.action == "set":
            # The draft ciphertext is copied as it is, so the plaintext is not needed here.
            await store._upsert_row(
                session,
                existing=active.get(draft.name),
                environment=environment,
                name=draft.name,
                value_encrypted=draft.value_encrypted or "",
                actor_id=ctx.actor_id,
                now=now,
            )
            changes.append({"name": draft.name, "change": "set"})
        else:
            if draft.name in active:
                await store._delete_row(
                    session, environment=environment, name=draft.name
                )
            changes.append({"name": draft.name, "change": "clear"})

    await store._delete_drafts(session, environment=environment)
    store._add_publish_event(
        session,
        AdminConfigPublishEvent(
            environment=environment,
            published_by=_uuid_or_none(ctx.actor_id),
            published_by_email=ctx.actor_email,
            published_at=now,
            reason=clean_reason,
            changes=changes,
        ),
    )
    await session.commit()

    names = [change["name"] for change in changes]
    audit(
        "publish",
        resource=AUDIT_RESOURCE,
        resource_id=f"{environment}:publish",
        organization_id=PLATFORM_ORG,
        user_id=ctx.actor_id,
        meta={
            "admin_email": ctx.actor_email,
            "environment": environment,
            "changes": [f"{c['name']}:{c['change']}" for c in changes],
            "changed_keys": names,
            "reason": clean_reason,
            "outcome": "published",
            "ip": ctx.ip,
            "request_id": ctx.request_id,
        },
    )
    await flush_pending(session)
    log.info(
        "config console: published %d change(s) to %s by %s",
        len(changes),
        environment,
        ctx.actor_id,
    )
    return {
        "environment": environment,
        "status": "published",
        "published_count": len(changes),
        "changed_keys": names,
        "active": True,
        "restart_required": True,
    }


async def reload_overrides(
    ctx: AuditContext, *, confirm: Optional[str], reason: Optional[str]
) -> dict[str, Any]:
    """Re-read active values into this process. Other workers keep their values until restart."""
    clean_reason = (reason or "").strip()
    if len(clean_reason) < MIN_REASON_LENGTH or len(clean_reason) > MAX_REASON_LENGTH:
        raise _reject(
            ctx,
            environment=None,
            name="reload",
            status=400,
            code="reason_length",
            message=f"Give a reason of {MIN_REASON_LENGTH} to {MAX_REASON_LENGTH} characters.",
        )
    if confirm != "RELOAD":
        raise _reject(
            ctx,
            environment=None,
            name="reload",
            status=400,
            code="confirm_mismatch",
            message="Type RELOAD in the confirm field.",
        )
    try:
        changed = await config_overrides.reload_stored_overrides()
    except Exception as exc:
        audit(
            "reload_failed",
            resource=AUDIT_RESOURCE,
            resource_id=f"{current_environment()}:reload",
            organization_id=PLATFORM_ORG,
            user_id=ctx.actor_id,
            meta={
                "admin_email": ctx.actor_email,
                "error_type": type(exc).__name__,
                "reason": clean_reason,
                "ip": ctx.ip,
                "request_id": ctx.request_id,
            },
        )
        raise ConfigConsoleError(503, "Reload failed. Check the server logs.") from exc
    audit(
        "reload",
        resource=AUDIT_RESOURCE,
        resource_id=f"{current_environment()}:reload",
        organization_id=PLATFORM_ORG,
        user_id=ctx.actor_id,
        meta={
            "admin_email": ctx.actor_email,
            "changed_keys": sorted(changed),
            "reason": clean_reason,
            "ip": ctx.ip,
            "request_id": ctx.request_id,
        },
    )
    return {
        "status": "reloaded",
        "changed_keys": sorted(changed),
        "note": "This process only. Restart all workers to apply every change.",
    }
