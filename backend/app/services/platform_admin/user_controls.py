"""Per-user account controls for the Super Admin console (section 3).

Suspend / reactivate and sign-out-everywhere for one platform user
account, reached only through the platform-admin dependency, which
re-verifies the actor's role from PostgreSQL and stamps the RLS service
context before any of this runs. Every accepted call is audit-logged by
the route.

Guard rails mirror the platform-role policy in
:mod:`app.services.platform_rbac`, so the console can never become a
privilege-escalation or lock-out path:

- Nobody acts on their own account here (an administrator's own
  sessions live on their account settings page).
- ``super_admin`` accounts are never controlled from the console, so
  the last super administrator cannot be suspended or signed out by
  anyone through this surface.
- A ``super_admin`` may control ``admin`` / ``manager`` / ``user``
  accounts; an ``admin`` may control only ``manager`` / ``user``
  accounts — never a peer administrator.

Suspension is effective immediately: the platform-admin gate and token
refresh both refuse a non-active account, and the route revokes every
session (access tokens included) once the status change is committed.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.billing import Subscription
from app.database.models.conversation import Conversation
from app.database.models.organization import Organization
from app.database.models.organization_member import (
    MemberStatus,
    OrganizationMember,
)
from app.database.models.usage import UsageCounter
from app.database.models.user import User, UserRole, UserStatus
from app.services.platform_admin.common import _enum_val

# Target roles each actor role may control. ``super_admin`` is absent
# from every set on purpose (see module docstring).
_CONTROLLABLE_BY: dict[UserRole, frozenset[UserRole]] = {
    UserRole.super_admin: frozenset({UserRole.admin, UserRole.manager, UserRole.user}),
    UserRole.admin: frozenset({UserRole.manager, UserRole.user}),
}

_STATUS_ACTIONS = {
    "suspend": UserStatus.suspended,
    "reactivate": UserStatus.active,
}


class PlatformUserNotFound(LookupError):
    """No live user account with that id (HTTP 404 at the route)."""


class PlatformUserControlError(ValueError):
    """The requested control is refused for this actor/target pair.

    Carries the HTTP status the route should answer with: 403 when the
    actor may not control this account, 409 when the account state does
    not allow the move.
    """

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        super().__init__(detail)


def can_control_user(actor_role: UserRole, target_role: UserRole) -> bool:
    """Whether ``actor_role`` may suspend/reactivate/sign out ``target_role``."""
    return target_role in _CONTROLLABLE_BY.get(actor_role, frozenset())


def platform_user_dict(user: User) -> dict[str, Any]:
    """Console view of one user account — identity and state fields only.

    Never credential or token material (``password_hash``,
    ``auth_subject``); the same field set as the platform users list.
    """
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.value,
        "status": user.status.value,
        "is_email_verified": bool(user.is_email_verified),
        "last_login_at": (
            user.last_login_at.isoformat() if user.last_login_at else None
        ),
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


async def _locked_controllable_user(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_role: UserRole,
) -> User:
    """Load one account locked for update, enforcing every guard rail.

    Soft-deleted accounts answer 404 (they are gone from the console's
    point of view, matching the users list); self-action and
    out-of-hierarchy targets answer 403 before anything is written.
    """
    user = await session.scalar(
        select(User).where(User.id == user_id).with_for_update()
    )
    if user is None or user.deleted_at is not None:
        raise PlatformUserNotFound(str(user_id))
    if user.id == actor_user_id:
        raise PlatformUserControlError(
            403, "You cannot use account controls on your own account."
        )
    if not can_control_user(actor_role, user.role):
        raise PlatformUserControlError(
            403, "Account controls are not permitted for this account."
        )
    return user


async def set_platform_user_status(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    action: str,
    actor_user_id: uuid.UUID,
    actor_role: UserRole,
) -> tuple[User, bool, str]:
    """Suspend or reactivate one account.

    Returns ``(user, changed, previous_status)``. Repeating the move
    that produced the current status is idempotent (``changed`` is
    False, nothing is written). A deleted-status account answers 409 —
    deletion is final and cannot be undone from the console.
    """
    target_status = _STATUS_ACTIONS[action]
    user = await _locked_controllable_user(
        session, user_id, actor_user_id=actor_user_id, actor_role=actor_role
    )
    previous = user.status.value
    if user.status == UserStatus.deleted:
        raise PlatformUserControlError(
            409, "This account has been deleted and cannot be changed."
        )
    if user.status == target_status:
        return user, False, previous
    user.status = target_status
    await session.commit()
    return user, True, previous


async def controllable_platform_user(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_role: UserRole,
) -> User:
    """The account a sign-out may target, with the same guard rails.

    Sign-out writes no account row — the route revokes the sessions —
    so this only resolves and authorises the target. Suspended accounts
    stay sign-out-able: revoking leftover sessions is exactly the point.
    """
    return await _locked_controllable_user(
        session, user_id, actor_user_id=actor_user_id, actor_role=actor_role
    )


# Memberships shown on one account's detail view. The summary counts and
# usage totals always cover every membership; only the listed rows cap.
PLATFORM_USER_DETAIL_MEMBERSHIP_LIMIT = 100


async def platform_user_detail(
    session: AsyncSession, user_id: uuid.UUID
) -> dict[str, Any] | None:
    """One account with its workspace memberships and usage summary.

    Read-only operator view behind ``GET /api/super-admin/users/{id}``.
    Returns ``None`` for an unknown or soft-deleted account, matching
    the users list (deleted accounts are gone from the console). The
    identity block is exactly :func:`platform_user_dict` — never
    credential or token material.

    Usage counters are recorded per workspace, not per person, so the
    totals here are the recorded totals of the workspaces this account
    is an active member of; they are not attributed to the account
    itself. Invited and removed memberships are listed with their
    stored status but contribute nothing to the usage, agent or
    conversation totals. Soft-deleted workspaces and memberships are
    excluded throughout.
    """
    user = await session.scalar(
        select(User).where(User.id == user_id, User.deleted_at.is_(None))
    )
    if user is None:
        return None

    membership_rows = (
        await session.execute(
            select(
                Organization,
                OrganizationMember,
                cast(Subscription.status, String),
            )
            .join(
                OrganizationMember,
                OrganizationMember.organization_id == Organization.id,
            )
            .outerjoin(Subscription, Subscription.organization_id == Organization.id)
            .where(
                OrganizationMember.user_id == user_id,
                OrganizationMember.deleted_at.is_(None),
                Organization.deleted_at.is_(None),
            )
            .order_by(Organization.name.asc(), Organization.id.asc())
            .limit(PLATFORM_USER_DETAIL_MEMBERSHIP_LIMIT)
        )
    ).all()

    status_rows = (
        await session.execute(
            select(
                cast(OrganizationMember.status, String),
                func.count(OrganizationMember.id),
            )
            .join(
                Organization,
                Organization.id == OrganizationMember.organization_id,
            )
            .where(
                OrganizationMember.user_id == user_id,
                OrganizationMember.deleted_at.is_(None),
                Organization.deleted_at.is_(None),
            )
            .group_by(OrganizationMember.status)
        )
    ).all()
    by_status = {str(row[0]): int(row[1] or 0) for row in status_rows}
    memberships_total = sum(by_status.values())

    owned_workspaces = int(
        await session.scalar(
            select(func.count(Organization.id)).where(
                Organization.owner_user_id == user_id,
                Organization.deleted_at.is_(None),
            )
        )
        or 0
    )

    def _active_workspace_count(model: Any) -> Any:
        return (
            select(func.count(model.id))
            .join(
                OrganizationMember,
                OrganizationMember.organization_id == model.organization_id,
            )
            .join(
                Organization,
                Organization.id == OrganizationMember.organization_id,
            )
            .where(
                OrganizationMember.user_id == user_id,
                OrganizationMember.status == MemberStatus.active,
                OrganizationMember.deleted_at.is_(None),
                Organization.deleted_at.is_(None),
                model.deleted_at.is_(None),
            )
        )

    agents = int(await session.scalar(_active_workspace_count(Agent)) or 0)
    conversations = int(
        await session.scalar(_active_workspace_count(Conversation)) or 0
    )

    usage_rows = (
        await session.execute(
            select(UsageCounter.metric, func.sum(UsageCounter.value))
            .join(
                OrganizationMember,
                OrganizationMember.organization_id == UsageCounter.organization_id,
            )
            .join(
                Organization,
                Organization.id == OrganizationMember.organization_id,
            )
            .where(
                OrganizationMember.user_id == user_id,
                OrganizationMember.status == MemberStatus.active,
                OrganizationMember.deleted_at.is_(None),
                Organization.deleted_at.is_(None),
            )
            .group_by(UsageCounter.metric)
            .order_by(UsageCounter.metric.asc())
        )
    ).all()

    listed_org_ids = [row[0].id for row in membership_rows]
    per_workspace_usage: dict[uuid.UUID, list[dict[str, Any]]] = {}
    if listed_org_ids:
        workspace_usage_rows = (
            await session.execute(
                select(
                    UsageCounter.organization_id,
                    UsageCounter.metric,
                    func.sum(UsageCounter.value),
                )
                .where(UsageCounter.organization_id.in_(listed_org_ids))
                .group_by(UsageCounter.organization_id, UsageCounter.metric)
                .order_by(UsageCounter.metric.asc())
            )
        ).all()
        for org_id, metric, value in workspace_usage_rows:
            per_workspace_usage.setdefault(org_id, []).append(
                {"metric": metric, "value": int(value or 0)}
            )

    return {
        "user": platform_user_dict(user),
        "summary": {
            "workspaces": memberships_total,
            "owned_workspaces": owned_workspaces,
            "active_memberships": by_status.get(MemberStatus.active.value, 0),
            "invited_memberships": by_status.get(MemberStatus.invited.value, 0),
            "removed_memberships": by_status.get(MemberStatus.removed.value, 0),
            "agents": agents,
            "conversations": conversations,
        },
        "memberships": [
            {
                "organization_id": str(org.id),
                "organization_name": org.name,
                "organization_slug": org.slug,
                "plan": _enum_val(org.plan),
                "subscription_status": subscription_status,
                "member_role": _enum_val(member.role),
                "member_status": _enum_val(member.status),
                "is_owner": org.owner_user_id == user_id,
                "joined_at": member.joined_at.isoformat() if member.joined_at else None,
                "membership_created_at": member.created_at.isoformat()
                if member.created_at
                else None,
                "organization_created_at": org.created_at.isoformat()
                if org.created_at
                else None,
                "usage": per_workspace_usage.get(org.id, []),
            }
            for org, member, subscription_status in membership_rows
        ],
        "memberships_total": memberships_total,
        "memberships_truncated": memberships_total > len(membership_rows),
        "usage": [
            {"metric": metric, "value": int(value or 0)} for metric, value in usage_rows
        ],
    }
