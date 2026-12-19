"""Account data export and account deletion (backend only).

Both operations act solely on the signed-in caller's own account; the caller
is resolved from the session subject, never from a client-supplied id.

Export scope is deliberately explicit: the account record, the recorded
signup consents, and the organizations/projects the caller belongs to.
Secrets (password hash, session tokens, API keys, provider credentials),
other members' personal data and organization content (conversations, leads,
knowledge documents) are excluded and named as excluded in the payload, so
the export never over-claims completeness.

Deletion is a confirmed, transactional soft-delete plus anonymisation:

* the caller must re-type their account email and the word ``DELETE``;
* deletion is refused while the caller owns an organization that still has
  other active members (ownership must be transferred, or the members
  removed, first) and while the caller is the only active platform
  super-admin (deleting the last one would lock out administration);
* organizations the caller solely owns are soft-deleted with their projects,
  memberships are removed, API keys in those organizations (and any the
  caller created elsewhere) are revoked, and pending invitations to the
  caller's email or into those organizations are revoked;
* the user row is anonymised (name, avatar and password hash cleared, email
  replaced with a non-deliverable placeholder so the original address can
  register afresh) and marked ``deleted``, which blocks sign-in and session
  refresh through the existing status checks.

Signup-consent and audit records are retained: after anonymisation they hold
no name or email, only the internal user id, the document versions accepted
and the fact that the account was deleted. Hard erasure of soft-deleted
rows, backups and provider-side copies is a retention-policy decision that
is still pending owner/legal approval; this module does not claim it.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Sequence, cast

from sqlalchemy import func, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.api_key import ApiKey
from app.database.models.organization import Organization
from app.database.models.organization_invitation import (
    InvitationStatus,
    OrganizationInvitation,
)
from app.database.models.organization_member import (
    MemberStatus,
    OrganizationMember,
)
from app.database.models.project import Project
from app.database.models.signup_consent import SignupConsent
from app.database.models.user import User, UserRole, UserStatus
from app.database.repositories.user_repository import UserRepository
from app.schemas.auth import (
    AccountExportResponse,
    DeleteAccountResponse,
    ExportedAccount,
    ExportedConsent,
    ExportedOrganization,
    ExportedProject,
)
from app.services.audit import audit

log = logging.getLogger("app.auth.account")

EXPORT_SCOPE = [
    "account profile",
    "recorded signup consents",
    "organizations and projects you belong to",
]

EXPORT_EXCLUDED = [
    "password hash, session tokens, API keys and provider credentials (secrets are never exported)",
    "other members' personal data",
    "organization content such as conversations, leads and knowledge documents",
]

RETENTION_NOTE = (
    "Your sign-in identity has been removed and your sessions revoked. "
    "Signup-consent and audit records are retained without your name or "
    "email. Workspaces only you belonged to are deleted and inaccessible; "
    "permanent erasure of retained records and backups follows the "
    "retention policy."
)


class AccountNotFoundError(LookupError):
    """No user row exists for the session subject."""


class AccountInactiveError(PermissionError):
    """The account exists but is not active (suspended or deleted)."""


class ConfirmationMismatchError(ValueError):
    """The typed confirmation email does not match the account email."""


class AccountDeletionBlockedError(RuntimeError):
    """Deletion is currently blocked; the message says what to do first."""


def _value(raw: object) -> str:
    """Enum-or-string to its plain string value."""
    return str(getattr(raw, "value", raw))


def build_account_export(
    user: User,
    consents: Sequence[SignupConsent],
    organizations: Sequence[tuple[Organization, OrganizationMember, Sequence[Project]]],
    *,
    exported_at: datetime,
) -> AccountExportResponse:
    """Assemble the export payload from already-fetched rows (pure)."""
    return AccountExportResponse(
        exported_at=exported_at,
        account=ExportedAccount(
            id=str(user.id),
            email=user.email,
            full_name=user.full_name,
            avatar_url=user.avatar_url,
            role=_value(user.role),
            status=_value(user.status),
            is_email_verified=bool(user.is_email_verified),
            created_at=user.created_at,
            last_login_at=user.last_login_at,
        ),
        signup_consents=[
            ExportedConsent(
                document=consent.document,
                version=consent.version,
                granted=bool(consent.granted),
                recorded_at=consent.recorded_at,
            )
            for consent in consents
        ],
        organizations=[
            ExportedOrganization(
                id=str(org.id),
                name=org.name,
                slug=org.slug,
                plan=_value(org.plan),
                is_owner=org.owner_user_id == user.id,
                membership_role=_value(member.role),
                membership_status=_value(member.status),
                joined_at=member.joined_at,
                created_at=org.created_at,
                projects=[
                    ExportedProject(
                        id=str(project.id),
                        name=project.name,
                        slug=project.slug,
                        status=_value(project.status),
                        is_default=bool(project.is_default),
                        created_at=project.created_at,
                    )
                    for project in projects
                ],
            )
            for org, member, projects in organizations
        ],
        scope=list(EXPORT_SCOPE),
        excluded=list(EXPORT_EXCLUDED),
    )


def validate_deletion(
    user: User,
    *,
    confirm_email: str,
    blocking_organization_slugs: Sequence[str],
    other_super_admin_exists: bool,
) -> None:
    """Refuse deletion that is unconfirmed or would strand other people."""
    if confirm_email.strip().lower() != user.email.strip().lower():
        raise ConfirmationMismatchError(
            "The email address typed does not match this account."
        )
    if blocking_organization_slugs:
        slugs = ", ".join(sorted(blocking_organization_slugs))
        raise AccountDeletionBlockedError(
            "You own workspace(s) with other active members "
            f"({slugs}). Transfer ownership or remove the other members "
            "before deleting your account."
        )
    if _value(user.role) == UserRole.super_admin.value and not other_super_admin_exists:
        raise AccountDeletionBlockedError(
            "You are the only active platform super-admin. Appoint another "
            "super-admin before deleting your account."
        )


async def _require_active_user(session: AsyncSession, auth_subject: str) -> User:
    user = await UserRepository(session).get_by_auth_subject(auth_subject)
    if user is None:
        raise AccountNotFoundError("Account not found. Please sign in again.")
    if _value(user.status) != UserStatus.active.value or user.deleted_at is not None:
        raise AccountInactiveError("This account is not active.")
    return user


async def export_account(
    session: AsyncSession, auth_subject: str
) -> AccountExportResponse:
    """Return the caller's own account export. Owner-only by construction."""
    user = await _require_active_user(session, auth_subject)

    consents = (
        await session.scalars(
            select(SignupConsent)
            .where(SignupConsent.user_id == user.id)
            .order_by(SignupConsent.document)
        )
    ).all()

    membership_rows = (
        await session.execute(
            select(OrganizationMember, Organization)
            .join(
                Organization,
                Organization.id == OrganizationMember.organization_id,
            )
            .where(
                OrganizationMember.user_id == user.id,
                OrganizationMember.deleted_at.is_(None),
                Organization.deleted_at.is_(None),
            )
            .order_by(Organization.created_at)
        )
    ).all()

    organizations: list[tuple[Organization, OrganizationMember, Sequence[Project]]] = []
    for member, org in membership_rows:
        projects = (
            await session.scalars(
                select(Project)
                .where(
                    Project.organization_id == org.id,
                    Project.deleted_at.is_(None),
                )
                .order_by(Project.created_at)
            )
        ).all()
        organizations.append((org, member, projects))

    audit(
        "export",
        resource="account",
        organization_id="",
        user_id=str(user.id),
        resource_id=str(user.id),
    )
    log.info("account_exported user=%s", user.id)
    return build_account_export(
        user,
        consents,
        organizations,
        exported_at=datetime.now(timezone.utc),
    )


async def delete_account(
    session: AsyncSession, auth_subject: str, *, confirm_email: str
) -> DeleteAccountResponse:
    """Delete and anonymise the caller's account in one transaction.

    The route revokes the caller's sessions and clears cookies after this
    commits; sign-in and refresh already refuse non-active accounts.
    """
    user = await _require_active_user(session, auth_subject)
    now = datetime.now(timezone.utc)

    owned_orgs = (
        await session.scalars(
            select(Organization).where(
                Organization.owner_user_id == user.id,
                Organization.deleted_at.is_(None),
            )
        )
    ).all()
    owned_org_ids = [org.id for org in owned_orgs]

    blocking_slugs: list[str] = []
    for org in owned_orgs:
        other_active = await session.scalar(
            select(func.count())
            .select_from(OrganizationMember)
            .where(
                OrganizationMember.organization_id == org.id,
                OrganizationMember.user_id != user.id,
                OrganizationMember.status == MemberStatus.active,
                OrganizationMember.deleted_at.is_(None),
            )
        )
        if other_active:
            blocking_slugs.append(org.slug)

    other_super_admin_exists = True
    if _value(user.role) == UserRole.super_admin.value:
        count = await session.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.id != user.id,
                User.role == UserRole.super_admin,
                User.status == UserStatus.active,
                User.deleted_at.is_(None),
            )
        )
        other_super_admin_exists = bool(count)

    validate_deletion(
        user,
        confirm_email=confirm_email,
        blocking_organization_slugs=blocking_slugs,
        other_super_admin_exists=other_super_admin_exists,
    )

    # Revoke API keys the caller could still use: keys in solely-owned
    # organizations and any key the caller created in other organizations.
    key_conditions = [ApiKey.created_by_user_id == user.id]
    if owned_org_ids:
        key_conditions.append(ApiKey.organization_id.in_(owned_org_ids))
    api_keys_revoked = cast(
        "CursorResult[Any]",
        await session.execute(
            update(ApiKey)
            .where(ApiKey.deleted_at.is_(None), or_(*key_conditions))
            .values(deleted_at=now)
        ),
    ).rowcount

    # Revoke pending invitations addressed to the caller and pending
    # invitations into organizations that are about to be deleted.
    invite_conditions = [OrganizationInvitation.email == user.email]
    if owned_org_ids:
        invite_conditions.append(
            OrganizationInvitation.organization_id.in_(owned_org_ids)
        )
    invitations_revoked = cast(
        "CursorResult[Any]",
        await session.execute(
            update(OrganizationInvitation)
            .where(
                OrganizationInvitation.status == InvitationStatus.pending,
                or_(*invite_conditions),
            )
            .values(status=InvitationStatus.revoked)
        ),
    ).rowcount

    if owned_org_ids:
        await session.execute(
            update(Project)
            .where(
                Project.organization_id.in_(owned_org_ids),
                Project.deleted_at.is_(None),
            )
            .values(deleted_at=now)
        )
        await session.execute(
            update(Organization)
            .where(Organization.id.in_(owned_org_ids))
            .values(deleted_at=now)
        )

    # Remove the caller's memberships everywhere, plus any remaining
    # (invited/removed) membership rows inside the deleted organizations.
    membership_conditions = [OrganizationMember.user_id == user.id]
    if owned_org_ids:
        membership_conditions.append(
            OrganizationMember.organization_id.in_(owned_org_ids)
        )
    memberships_removed = cast(
        "CursorResult[Any]",
        await session.execute(
            update(OrganizationMember)
            .where(
                OrganizationMember.deleted_at.is_(None),
                or_(*membership_conditions),
            )
            .values(status=MemberStatus.removed, deleted_at=now)
        ),
    ).rowcount

    user_id = user.id
    user.status = UserStatus.deleted
    user.deleted_at = now
    user.email = f"deleted+{user_id}@deleted.invalid"
    user.full_name = None
    user.avatar_url = None
    user.password_hash = None
    user.is_email_verified = False
    user.last_login_at = None

    audit(
        "delete",
        resource="account",
        organization_id="",
        user_id=str(user_id),
        resource_id=str(user_id),
        meta={
            "organizations_deleted": len(owned_org_ids),
            "memberships_removed": memberships_removed,
            "api_keys_revoked": api_keys_revoked,
            "invitations_revoked": invitations_revoked,
        },
    )
    await session.commit()
    log.info("account_deleted user=%s", user_id)
    return DeleteAccountResponse(
        message="Your account has been deleted.",
        deleted_at=now,
        organizations_deleted=len(owned_org_ids),
        memberships_removed=memberships_removed,
        api_keys_revoked=api_keys_revoked,
        invitations_revoked=invitations_revoked,
        retention_note=RETENTION_NOTE,
    )
