"""Platform-admin (Super Admin Control Center) authentication.

The customer dashboard is org-scoped via :func:`get_current_organization`.
The Super Admin Control Center is *platform*-scoped and is authorized from
the PostgreSQL ``users.role`` value after resolving the verified auth subject.

Trust model (defence in depth):
  1. The caller must present a valid access token (verified upstream by
     :func:`get_current_user_claims`).
  2. Their server-side PostgreSQL platform role must be ``super_admin`` or
     ``admin``. Organization membership roles and token role claims are not
     sufficient.

Anything else is a hard 403.

Unlike :func:`get_current_organization`, this dependency does not pin a
tenant: platform admins read across tenants. Instead it stamps an
explicit RLS service context (``app.bypass_rls = 'on'``, see
``app.database.rls``) after the platform role is verified, so the
row-level-security policies admit cross-tenant reads only through this
authorised path — an unstamped session sees no tenant rows at all.
Stamping fails closed (HTTP 503).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.user import User, UserRole
from app.database.rls import RLSContextError, stamp_service_context
from app.database.session import get_db
from app.middleware.jwt_auth import get_current_user_claims

log = logging.getLogger("app.super_admin")


@dataclass(frozen=True)
class PlatformAdminContext:
    """Verified identity of a platform administrator."""

    user_id: uuid.UUID
    auth_subject: str
    email: str
    full_name: str | None
    role: UserRole


async def get_platform_admin(
    claims: dict = Depends(get_current_user_claims),
    session: AsyncSession = Depends(get_db),
) -> PlatformAdminContext:
    """FastAPI dependency: resolve + authorise the calling platform admin."""
    auth_subject = claims.get("sub")
    if not auth_subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token claims.",
        )

    # The users policy admits only the pinned user or the service
    # context; nobody is pinned yet, so stamp service for the resolution
    # lookup itself (without this, every platform admin 403s once RLS
    # enforces), then re-stamp with the verified user id below.
    try:
        await stamp_service_context(session, reason="platform_admin_resolution")
    except RLSContextError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Platform context could not be established. Please retry.",
        ) from None
    user = await session.scalar(select(User).where(User.auth_subject == auth_subject))
    if (
        user is None
        or user.status.value != "active"
        or user.role not in {UserRole.super_admin, UserRole.admin}
    ):
        # Same opaque message whether the user is unknown or simply not an
        # administrator — never reveal role policy details.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator access required.",
        )

    try:
        await stamp_service_context(session, user_id=user.id, reason="platform_admin")
    except RLSContextError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Platform context could not be established. Please retry.",
        ) from None

    return PlatformAdminContext(
        user_id=user.id,
        auth_subject=auth_subject,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
    )


async def require_backup_recording_token(
    x_oraone_backup_token: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> None:
    """Authenticate a host backup/drill status recording.

    The backup scripts run on the host with no user session, so they
    present the shared ``ORAONE_BACKUP_STATUS_TOKEN`` in the
    ``X-OraOne-Backup-Token`` header. Fails closed: no token (or one
    shorter than the minimum) configured on the server means recording
    is unavailable (503), and a missing/wrong token is refused (401)
    with a constant-time comparison. Only after authentication is the
    RLS service context stamped, so the write lands under the same
    service-only policy the console reads through.
    """
    from app.services.platform_admin.backup_records import (
        verify_recording_token,
    )

    verdict = verify_recording_token(x_oraone_backup_token)
    if verdict == "not_configured":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Backup status recording is not configured.",
        )
    if verdict != "ok":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Backup recording authentication required.",
        )
    try:
        await stamp_service_context(session, reason="backup_status_recording")
    except RLSContextError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Platform context could not be established. Please retry.",
        ) from None
