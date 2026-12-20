"""Super Admin audit helper (split from routes.py)."""

from __future__ import annotations

from typing import (
    Any,
    Optional,
)
from fastapi import Request
from app.api.super_admin.deps import PlatformAdminContext
from app.services.audit import audit


def _audit(
    admin: PlatformAdminContext,
    action: str,
    resource: str,
    *,
    resource_id: Optional[str] = None,
    before: Optional[dict[str, Any]] = None,
    after: Optional[dict[str, Any]] = None,
    request: Optional[Request] = None,
    reason: Optional[str] = None,
    **meta: Any,
) -> None:
    """Emit a platform-admin audit record.

    Change-carrying calls should pass ``before``/``after`` snapshots plus the
    ``request`` so the actor's IP and request id are captured — entitlement
    changes are never made silently.
    """
    request_meta: dict[str, Any] = {}
    if request is not None:
        request_meta["ip"] = request.client.host if request.client else None
        request_meta["request_id"] = request.headers.get("x-request-id")
    if reason is not None:
        request_meta["reason"] = reason
    audit(
        action,
        resource=resource,
        resource_id=resource_id,
        organization_id="platform",
        user_id=str(admin.user_id),
        before=before,
        after=after,
        meta={"admin_email": admin.email, **request_meta, **meta},
    )
