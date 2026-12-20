"""Admin configuration console: read model, drafts, guarded publish and audit.

Read rules:
  * Secrets are never returned in full. The API returns set / not set and a
    masked tail of at most four characters.
  * Plain values are returned only for the ``local`` environment. Production
    values are never returned; production shows set / not set.
  * A deployment only knows its own process environment. For the other
    environment, only console-stored rows are visible, and the source says so.

Audit rules:
  * Every saved draft, discarded draft, publish and refused request is
    audited with who, which key or environment, when, and why.
  * Secret values never appear in audit records or publish events. Plain
    values are never written to the audit log by the draft or publish flow.

Implementation lives in this package's modules; this package re-exports
every name the former single module exposed so existing imports keep working.
"""

from __future__ import annotations

from app.services.audit import audit, flush_pending
from app.services.config_console.common import (
    AUDIT_RESOURCE,
    HISTORY_LIMIT,
    MAX_REASON_LENGTH,
    MAX_VALUE_LENGTH,
    MIN_REASON_LENGTH,
    PLATFORM_ORG,
    AuditContext,
    ConfigConsoleError,
    _decrypt_value,
    _describe,
    _uuid_or_none,
    _validate_value,
    current_environment,
    log,
)
from app.services.config_console.drafts import discard_draft, save_draft
from app.services.config_console.guards import (
    _audit_draft,
    _audit_rejected,
    _check_target,
    _reject,
)
from app.services.config_console.publish import publish_drafts, reload_overrides
from app.services.config_console.read import (
    _restart_pending,
    list_config,
    list_drafts,
    publish_history,
)
from app.services.config_console.store import (
    _add_publish_event,
    _delete_draft,
    _delete_drafts,
    _delete_row,
    _fetch_drafts,
    _fetch_publish_events,
    _fetch_rows,
    _upsert_draft,
    _upsert_row,
)

__all__ = [
    "AUDIT_RESOURCE",
    "HISTORY_LIMIT",
    "MAX_REASON_LENGTH",
    "MAX_VALUE_LENGTH",
    "MIN_REASON_LENGTH",
    "PLATFORM_ORG",
    "AuditContext",
    "ConfigConsoleError",
    "audit",
    "current_environment",
    "discard_draft",
    "flush_pending",
    "list_config",
    "list_drafts",
    "log",
    "publish_drafts",
    "publish_history",
    "reload_overrides",
    "save_draft",
    "_add_publish_event",
    "_audit_draft",
    "_audit_rejected",
    "_check_target",
    "_decrypt_value",
    "_delete_draft",
    "_delete_drafts",
    "_delete_row",
    "_describe",
    "_fetch_drafts",
    "_fetch_publish_events",
    "_fetch_rows",
    "_reject",
    "_restart_pending",
    "_upsert_draft",
    "_upsert_row",
    "_uuid_or_none",
    "_validate_value",
]
