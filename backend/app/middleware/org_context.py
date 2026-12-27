"""Organization-context middleware (Phase 5).

This is the single source of truth for *which tenant* an authenticated
request is acting on. The frontend can never override this — we resolve
the org-id strictly from server-side state:

    access token  →  users.auth_subject  →  organization_members  →  organizations.id

The dependency is asynchronous and DB-backed; downstream business
endpoints get an `OrgContext` object holding the verified `user_id`,
`organization_id`, and `membership_role`. Repositories must scope every
query by `OrgContext.organization_id`.

This module stamps `app.org_id` / `app.user_id` on the session (via
``app.database.rls``, fail-closed and re-stamped after every commit) for
the PostgreSQL RLS policies: since the 27 December 2026 cutover the app
connects as the non-owner ``oraone_app`` role and the database enforces
tenant isolation as a second line of defence. Application-level tenant
scoping remains mandatory as the first line — see
``docs/security/ROW-LEVEL-SECURITY.md``.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.organization import Organization
from app.database.models.organization_member import (
    MemberStatus,
    OrganizationMember,
)
from app.database.models.user import User
from app.database.rls import RLSContextError, stamp_org_context, stamp_service_context
from app.database.session import get_db
from app.core.log_redaction import fingerprint
from app.middleware.access_log import request_route_label
from app.middleware.jwt_auth import get_current_user_claims

log = logging.getLogger("app.org_context")


@dataclass(frozen=True)
class OrgContext:
    """Verified tenant context for the current request.

    Attributes:
        user_id: The Postgres ``users.id`` for the caller (UUID).
        auth_subject: The token subject claim — handy for audit logs.
        organization_id: The org the request is acting on (UUID). All
            business-domain queries MUST be scoped by this value.
        membership_role: The caller's role inside ``organization_id``
            (``owner`` / ``admin`` / ``member`` / ``viewer``). Used for
            authorisation checks; repositories don't read it.
    """

    user_id: uuid.UUID
    auth_subject: str
    organization_id: uuid.UUID
    membership_role: str
    platform_role: str = "user"


async def apply_rls_on_session(session: AsyncSession, ctx: OrgContext) -> None:
    """Stamp the SQL session with the active tenant, failing closed.

    Delegates to :func:`app.database.rls.stamp_org_context`: the pin is
    re-applied after every commit on this session, and a stamp failure
    raises :class:`RLSContextError` instead of logging and continuing
    with no tenant pinned.
    """
    await stamp_org_context(
        session, organization_id=ctx.organization_id, user_id=ctx.user_id
    )


async def _resolve_org_from_db(
    session: AsyncSession, auth_subject: str
) -> Optional[tuple[User, OrganizationMember, Organization]]:
    """Walk users → organization_members → organizations.

    Returns the user's *primary* (most recently joined, active) membership.
    Returns ``None`` if the user has no Postgres row yet, or no active
    membership.
    """
    user = await session.scalar(select(User).where(User.auth_subject == auth_subject))
    if user is None:
        return None

    member = await session.scalar(
        select(OrganizationMember)
        .where(OrganizationMember.user_id == user.id)
        .where(OrganizationMember.status == MemberStatus.active)
        .order_by(OrganizationMember.joined_at.desc().nullslast())
        .limit(1)
    )
    if member is None:
        return None

    org = await session.scalar(
        select(Organization)
        .where(Organization.id == member.organization_id)
        .where(Organization.deleted_at.is_(None))
    )
    if org is None:
        return None

    return user, member, org


async def get_current_organization(
    request: Request,
    claims: dict = Depends(get_current_user_claims),
    session: AsyncSession = Depends(get_db),
) -> OrgContext:
    """FastAPI dependency that returns a verified ``OrgContext``.

    Trust model:
      - Caller's identity comes from the access token (already
        cryptographically verified by ``get_current_user_claims``).
      - The org id is *resolved server-side* from membership data; any
        ``X-Org-Id`` / ``organization_id`` body field from the client is
        intentionally ignored to prevent IDOR / tenant-spoofing.
      - The session is stamped with ``app.org_id`` / ``app.user_id`` for
        the RLS policies (fail-closed: HTTP 503 if the stamp fails).
    """
    auth_subject = claims.get("sub")
    if not auth_subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token claims.",
        )

    # Identity tables are RLS-scoped to the pinned user/org (migration
    # 0079_rls_stage2), but org resolution reads them *before* either can
    # be pinned — the auth subject is all we have. Stamp an explicit,
    # reason-logged service context for this lookup only; it is replaced
    # by the tenant context below before any business query runs, and a
    # failed stamp fails closed (503) instead of resolving unstamped.
    try:
        await stamp_service_context(session, reason="org_resolution")
    except RLSContextError:
        log.error("rls_session_stamp_failed phase=org_resolution")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant context could not be established. Please retry.",
        ) from None

    found = await _resolve_org_from_db(session, auth_subject)
    if not found:
        # The caller is authenticated but doesn't have a Postgres
        # identity yet. They must call GET /api/auth/identity first
        # (Phase 3 endpoint) to bootstrap their user + personal org.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "No organization context for this user. Call "
                "GET /api/auth/identity to provision your workspace, "
                "then retry."
            ),
        )

    user, member, org = found
    if user.status.value != "active":
        # Disabled accounts lose tenant access immediately, even with a
        # still-valid access token.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been disabled.",
        )
    ctx = OrgContext(
        user_id=user.id,
        auth_subject=auth_subject,
        organization_id=org.id,
        membership_role=member.role.value,
        platform_role=user.role.value,
    )

    # Attach to the request for easy logging downstream (e.g. access logs).
    request.state.org_context = ctx
    request.state.org_hash = fingerprint(ctx.organization_id)
    try:
        await apply_rls_on_session(session, ctx)
    except RLSContextError:
        # Fail closed: never serve tenant data on a session whose tenant
        # pin could not be established.
        log.error(
            "rls_session_stamp_failed actor=%s org=%s route=%s",
            fingerprint(ctx.user_id),
            request.state.org_hash,
            request_route_label(request),
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant context could not be established. Please retry.",
        ) from None

    log.info(
        "org_context actor=%s org=%s role=%s route=%s",
        fingerprint(ctx.user_id),
        request.state.org_hash,
        ctx.membership_role,
        request_route_label(request),
    )
    return ctx


def require_role(*allowed: str):
    """Dependency factory: 403 unless caller's role is in ``allowed``.

    Usage:
        @router.delete("/agents/{id}",
                       dependencies=[Depends(require_role("owner", "admin"))])
    """
    allowed_set = {r.lower() for r in allowed}

    async def _checker(
        ctx: OrgContext = Depends(get_current_organization),
    ) -> OrgContext:
        if ctx.membership_role.lower() not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Role '{ctx.membership_role}' is not permitted here "
                    f"(requires one of: {sorted(allowed_set)})."
                ),
            )
        return ctx

    return _checker


def require_permission(*needed: str):
    """Dependency factory: 403 unless the caller's role grants every
    permission in ``needed`` (Phase 12 RBAC).

    Preferred over ``require_role`` for new endpoints — it expresses the
    capability being guarded rather than hard-coding role names, so the
    permission matrix in ``app.core.permissions`` stays the single source
    of truth.

    Usage:
        @router.post("/agents",
                     dependencies=[Depends(require_permission("agents.write"))])
    """
    from app.core.permissions import has_permission

    required = tuple(needed)

    async def _checker(
        ctx: OrgContext = Depends(get_current_organization),
    ) -> OrgContext:
        missing = [p for p in required if not has_permission(ctx.membership_role, p)]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Role '{ctx.membership_role}' lacks required "
                    f"permission(s): {missing}."
                ),
            )
        return ctx

    return _checker
