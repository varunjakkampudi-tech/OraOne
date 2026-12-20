"""Validation and audit guards for config console writes."""

from __future__ import annotations

from typing import Optional

from app.core.config_registry import BY_NAME, ENVIRONMENTS, ConfigKey
from app.services.audit import audit
from app.services.config_console.common import (
    AUDIT_RESOURCE,
    MAX_REASON_LENGTH,
    MIN_REASON_LENGTH,
    PLATFORM_ORG,
    AuditContext,
    ConfigConsoleError,
)


def _audit_rejected(
    ctx: AuditContext, *, environment: Optional[str], name: str, code: str
) -> None:
    """Record a refused request. No value of any kind is recorded."""
    audit(
        "config_write_rejected",
        resource=AUDIT_RESOURCE,
        resource_id=f"{environment or '?'}:{name}",
        organization_id=PLATFORM_ORG,
        user_id=ctx.actor_id,
        meta={
            "admin_email": ctx.actor_email,
            "environment": environment,
            "key": name,
            "reason_code": code,
            "ip": ctx.ip,
            "request_id": ctx.request_id,
        },
    )


def _reject(
    ctx: AuditContext,
    *,
    environment: Optional[str],
    name: str,
    status: int,
    code: str,
    message: str,
) -> ConfigConsoleError:
    _audit_rejected(ctx, environment=environment, name=name, code=code)
    return ConfigConsoleError(status, message)


def _check_target(
    ctx: AuditContext,
    *,
    environment: str,
    name: str,
    confirm: Optional[str],
    reason: Optional[str],
) -> tuple[ConfigKey, str]:
    """Check the key, environment, confirmation and reason for a draft write."""
    key: Optional[ConfigKey] = BY_NAME.get(name)
    if key is None:
        raise _reject(
            ctx,
            environment=environment,
            name=name,
            status=404,
            code="unknown_key",
            message="Unknown configuration key.",
        )
    if environment not in ENVIRONMENTS:
        raise _reject(
            ctx,
            environment=environment,
            name=name,
            status=400,
            code="bad_environment",
            message="Environment must be local or production.",
        )
    if environment not in key.environments:
        raise _reject(
            ctx,
            environment=environment,
            name=name,
            status=400,
            code="not_applicable",
            message="This key does not apply to that environment.",
        )
    if not key.console_managed:
        raise _reject(
            ctx,
            environment=environment,
            name=name,
            status=400,
            code="not_console_managed",
            message="This key is managed outside the console and is read-only here.",
        )
    if confirm != name:
        raise _reject(
            ctx,
            environment=environment,
            name=name,
            status=400,
            code="confirm_mismatch",
            message="Type the exact key name in the confirm field.",
        )
    clean_reason = (reason or "").strip()
    if len(clean_reason) < MIN_REASON_LENGTH or len(clean_reason) > MAX_REASON_LENGTH:
        raise _reject(
            ctx,
            environment=environment,
            name=name,
            status=400,
            code="reason_length",
            message=f"Give a reason of {MIN_REASON_LENGTH} to {MAX_REASON_LENGTH} characters.",
        )
    return key, clean_reason


def _audit_draft(
    ctx: AuditContext,
    key: ConfigKey,
    environment: str,
    *,
    action: str,
    change: Optional[str],
    reason: Optional[str],
    outcome: str,
) -> None:
    """Audit a draft change. Key name and change type only, never a value."""
    audit(
        action,
        resource=AUDIT_RESOURCE,
        resource_id=f"{environment}:{key.name}",
        organization_id=PLATFORM_ORG,
        user_id=ctx.actor_id,
        meta={
            "admin_email": ctx.actor_email,
            "environment": environment,
            "key": key.name,
            "kind": key.kind,
            "change": change,
            "reason": reason,
            "outcome": outcome,
            "ip": ctx.ip,
            "request_id": ctx.request_id,
        },
    )
