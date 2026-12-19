"""Seed the existing account the real-backend journey signs in as.

The journey (``e2e/journey.spec.ts``) never registers: sign-up may be closed
by the legal gate, and creating an account needs terms acceptance. It signs
in with an emailed code instead, so CI needs one pre-existing, active,
email-verified account. No password is set (the journey is passwordless).

The account also gets its organization up front, on the Business plan. That
grant is load-bearing, not cosmetic: sign-in auto-provisions an organization
with a first project, and the Free plan allows exactly one project and one
knowledge base, so the journey's own workspace creation would be refused
with HTTP 402. This mirrors ``seed_dev_users.py``; CI must also set
``ORAONE_FREE_ACCESS_ONLY=false`` or the free-access guard resets the plan
back to Free. No workspace/project is seeded — the journey creates its own,
which is part of what it proves.

The address comes from ``E2E_JOURNEY_EMAIL`` (default
``journey@example.com``) so the workflow and the spec read the same value.
The domain must pass the API's email validation, which rejects reserved
names such as ``.test`` — hence ``example.com``, captured by Mailpit and
never delivered anywhere.
Re-running is safe: the account's role, status and verified flag are reset.

Refuses to run unless ``ENVIRONMENT`` is explicitly ``development``, the
same guard as ``seed_dev_users.py``, so this account can never be seeded on
a server.

Usage (from the ``backend`` folder, after ``alembic upgrade head``):

    ENVIRONMENT=development E2E_JOURNEY_EMAIL=journey@example.com \\
        python scripts/seed_e2e_journey.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

# Importing settings loads backend/.env, so ENVIRONMENT below sees the same
# values the API would.
from app.core.config import settings  # noqa: E402,F401
from app.database import session as db  # noqa: E402
from app.database.models.billing import Plan, PlanCode  # noqa: E402
from app.database.models.organization import Organization, OrgPlan  # noqa: E402
from app.database.models.organization_member import (  # noqa: E402
    MemberRole,
    MemberStatus,
    OrganizationMember,
)
from app.database.models.user import User, UserRole, UserStatus  # noqa: E402
from app.services import billing_service  # noqa: E402

DEFAULT_EMAIL = "journey@example.com"


async def _ensure_business_org(session, user: User) -> Organization:
    """The journey account's organization, on the Business plan.

    Reuses the organization the account already owns (so re-running the seed
    after a journey run keeps the same org), otherwise creates it. Sign-in
    identity provisioning reuses an existing organization instead of
    auto-creating one with a first project.
    """
    org = await session.scalar(
        select(Organization).where(Organization.owner_user_id == user.id)
    )
    if org is None:
        slug = "journey-workspace"
        taken = await session.scalar(
            select(Organization).where(Organization.slug == slug)
        )
        if taken is not None:
            slug = f"journey-workspace-{user.id.hex[:8]}"
        org = Organization(
            name="Journey Workspace",
            slug=slug,
            plan=OrgPlan.growth,
            owner_user_id=user.id,
        )
        session.add(org)
        await session.flush()
    member = await session.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.user_id == user.id,
        )
    )
    if member is None:
        session.add(
            OrganizationMember(
                organization_id=org.id,
                user_id=user.id,
                role=MemberRole.owner,
                status=MemberStatus.active,
            )
        )
    else:
        member.role = MemberRole.owner
        member.status = MemberStatus.active
    await billing_service.ensure_plans_seeded(session)
    business = await session.scalar(select(Plan).where(Plan.code == PlanCode.business))
    if business is None:
        raise RuntimeError("Business plan is missing after seeding plans.")
    sub = await billing_service.get_or_create_subscription(session, org.id)
    sub.plan_id = business.id
    org.plan = OrgPlan.growth
    return org


async def seed(email: str) -> None:
    """Upsert the journey account as an active, verified regular user."""
    db.init_engine()
    assert db.AsyncSessionLocal is not None
    async with db.AsyncSessionLocal() as session:
        user = await session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                auth_subject=str(uuid.uuid4()),
                email=email,
                full_name="Journey User",
            )
            session.add(user)
        user.full_name = "Journey User"
        user.role = UserRole.user
        user.status = UserStatus.active
        user.is_email_verified = True
        # Passwordless by design: no password hash, so only the emailed
        # code can sign this account in.
        user.password_hash = None
        await session.flush()
        org = await _ensure_business_org(session, user)
        await session.commit()
    await db.dispose_engine()
    print(
        f"seeded journey account {email} (active, email verified, no password, "
        f"organization {org.id} on the business plan)"
    )


def main() -> int:
    """Entry point. Returns a process exit code."""
    environment = os.environ.get("ENVIRONMENT", "").strip().lower()
    if environment != "development":
        print(
            "Refusing to seed: ENVIRONMENT must be explicitly 'development' "
            f"(got {environment or 'unset'!r}).",
            file=sys.stderr,
        )
        return 1
    email = os.environ.get("E2E_JOURNEY_EMAIL", "").strip().lower() or DEFAULT_EMAIL
    if "@" not in email:
        print(f"E2E_JOURNEY_EMAIL is not an email address: {email!r}", file=sys.stderr)
        return 1
    asyncio.run(seed(email))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
