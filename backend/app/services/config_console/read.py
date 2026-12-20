"""Read model for the admin configuration console. Never returns secrets."""

from __future__ import annotations

import os
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import config_overrides
from app.core.config_registry import (
    BY_NAME,
    ENVIRONMENTS,
    GROUPS,
    REGISTRY,
    mask_secret,
)
from app.services.config_console import store
from app.services.config_console.common import (
    HISTORY_LIMIT,
    ConfigConsoleError,
    _decrypt_value,
    _describe,
    current_environment,
)


async def _restart_pending(session: AsyncSession, runtime: str) -> bool:
    """True when this process runs an environment whose latest publish came after it started."""
    events = await store._fetch_publish_events(session, runtime, 1)
    return bool(events) and events[0].published_at > config_overrides.PROCESS_STARTED_AT


async def list_config(
    session: AsyncSession, *, environment: Optional[str] = None
) -> dict[str, Any]:
    """Return the registry with per-environment status. Never returns secrets."""
    runtime = current_environment()
    env = environment or runtime
    if env not in ENVIRONMENTS:
        raise ConfigConsoleError(400, "Environment must be local or production.")
    visible = env == runtime

    rows = {row.name: row for row in await store._fetch_rows(session, env)}
    drafts = await store._fetch_drafts(session, env)
    draft_names = {draft.name for draft in drafts}
    restart_required = await _restart_pending(session, runtime)

    items: list[dict[str, Any]] = []
    for key in REGISTRY:
        if env not in key.environments:
            continue
        row = rows.get(key.name)
        deployment_value = os.environ.get(key.name) if visible else None
        stored_value = _decrypt_value(row.value_encrypted) if row is not None else None

        if row is not None:
            is_set = True
            source = "console"
            effective: Optional[str] = stored_value
        elif visible and deployment_value:
            is_set = True
            source = "deployment"
            effective = deployment_value
        else:
            is_set = False
            source = "unknown" if not visible else "not_set"
            effective = None

        item: dict[str, Any] = {
            "name": key.name,
            "group": key.group,
            "kind": key.kind,
            "required": key.required,
            "description": key.description,
            "console_managed": key.console_managed,
            "is_set": is_set,
            "source": source,
            "overridden": row is not None,
            "draft_pending": key.name in draft_names,
        }
        if key.kind == "secret":
            item["masked_tail"] = mask_secret(effective) if is_set else None
            item["value"] = None
        else:
            item["masked_tail"] = None
            show_plain = env == "local" and is_set
            item["value"] = effective if show_plain else None
        items.append(item)

    return {
        "environment": env,
        "runtime_environment": runtime,
        "deployment_visible": visible,
        "restart_required": restart_required,
        "draft_count": len(drafts),
        "groups": list(GROUPS),
        "items": items,
    }


async def list_drafts(session: AsyncSession, *, environment: str) -> dict[str, Any]:
    """Pending drafts with a masked before and after for each key."""
    if environment not in ENVIRONMENTS:
        raise ConfigConsoleError(400, "Environment must be local or production.")
    runtime = current_environment()
    active = {row.name: row for row in await store._fetch_rows(session, environment)}
    entries: list[dict[str, Any]] = []
    for draft in sorted(
        await store._fetch_drafts(session, environment), key=lambda d: d.name
    ):
        key = BY_NAME.get(draft.name)
        if key is None:
            continue
        before_stored = (
            _decrypt_value(active[draft.name].value_encrypted)
            if draft.name in active
            else None
        )
        if draft.action == "set":
            after_stored = _decrypt_value(draft.value_encrypted)
            readable = after_stored is not None
        else:
            after_stored = None
            readable = True
        entries.append(
            {
                "name": key.name,
                "group": key.group,
                "kind": key.kind,
                "action": draft.action,
                "readable": readable,
                "changed": before_stored != after_stored,
                "before": _describe(key, before_stored, environment),
                "after": _describe(key, after_stored, environment),
                "updated_at": draft.updated_at.isoformat()
                if draft.updated_at
                else None,
            }
        )
    return {
        "environment": environment,
        "runtime_environment": runtime,
        "deployment_visible": environment == runtime,
        "publish_required": bool(entries),
        "drafts": entries,
    }


async def publish_history(
    session: AsyncSession, *, environment: str, limit: int = HISTORY_LIMIT
) -> dict[str, Any]:
    """The most recent publishes. Key names and change types only."""
    if environment not in ENVIRONMENTS:
        raise ConfigConsoleError(400, "Environment must be local or production.")
    events = await store._fetch_publish_events(
        session, environment, min(limit, HISTORY_LIMIT)
    )
    return {
        "environment": environment,
        "items": [
            {
                "id": str(event.id),
                "published_at": event.published_at.isoformat(),
                "published_by_email": event.published_by_email,
                "reason": event.reason,
                "changes": list(event.changes or []),
            }
            for event in events
        ],
    }
