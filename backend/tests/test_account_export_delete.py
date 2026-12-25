"""Account data export and account deletion (/api/auth/account*).

Unit tests cover the pure export assembly, the deletion guards and the
route contract without a database. Integration tests exercise the real
transaction against Postgres and skip when it is unreachable, matching the
other DB-backed suites.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import AsyncIterator

import pytest
import pytest_asyncio
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def isolated_rate_limit_cache(monkeypatch):
    from app.middleware import rate_limit
    from app.services.cache import get_shared_cache

    cache = get_shared_cache(f"test-account-{uuid.uuid4().hex}")
    monkeypatch.setattr(rate_limit, "_cache", lambda: cache)


def _postgres_reachable() -> bool:
    import asyncpg

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        return False
    dsn = url.replace("postgresql+asyncpg://", "postgresql://").replace(
        "postgresql+psycopg2://", "postgresql://"
    )

    async def _probe() -> bool:
        try:
            conn = await asyncio.wait_for(asyncpg.connect(dsn), timeout=3)
            await conn.close()
            return True
        except Exception:
            return False

    try:
        return asyncio.run(_probe())
    except RuntimeError:
        return False


REQUIRES_DB = pytest.mark.skipif(
    not _postgres_reachable(),
    reason="Postgres is not reachable from this host.",
)

NOW = datetime(2026, 12, 18, tzinfo=timezone.utc)


def _user(**overrides):
    from app.database.models.user import UserRole, UserStatus

    fields = {
        "id": uuid.uuid4(),
        "auth_subject": str(uuid.uuid4()),
        "email": "person@example.com",
        "full_name": "Test Person",
        "avatar_url": None,
        "password_hash": "must-never-be-exported",
        "is_email_verified": True,
        "role": UserRole.user,
        "status": UserStatus.active,
        "deleted_at": None,
        "created_at": NOW,
        "last_login_at": NOW,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


# ── Export assembly (pure) ────────────────────────────────────────────────


def test_export_contains_account_consents_and_organizations_without_secrets():
    from app.database.models.organization import OrgPlan
    from app.database.models.organization_member import MemberRole, MemberStatus
    from app.database.models.project import ProjectStatus
    from app.services.account_service import build_account_export

    user = _user()
    org = SimpleNamespace(
        id=uuid.uuid4(),
        name="Acme",
        slug="acme",
        plan=OrgPlan.free,
        owner_user_id=user.id,
        created_at=NOW,
    )
    member = SimpleNamespace(
        role=MemberRole.owner,
        status=MemberStatus.active,
        joined_at=NOW,
    )
    project = SimpleNamespace(
        id=uuid.uuid4(),
        name="Main",
        slug="main",
        status=ProjectStatus.active,
        is_default=True,
        created_at=NOW,
    )
    consent = SimpleNamespace(
        document="terms", version="2026-01", granted=True, recorded_at=NOW
    )

    export = build_account_export(
        user, [consent], [(org, member, [project])], exported_at=NOW
    )
    payload = export.model_dump(mode="json")

    assert payload["account"]["email"] == "person@example.com"
    assert payload["signup_consents"][0]["document"] == "terms"
    assert payload["organizations"][0]["is_owner"] is True
    assert payload["organizations"][0]["projects"][0]["slug"] == "main"
    # Scope is stated, and no secret material appears anywhere.
    assert payload["scope"] and payload["excluded"]
    assert "must-never-be-exported" not in str(payload)
    assert "password" not in payload["account"]


def test_export_marks_non_owned_organization():
    from app.database.models.organization import OrgPlan
    from app.database.models.organization_member import MemberRole, MemberStatus
    from app.services.account_service import build_account_export

    user = _user()
    org = SimpleNamespace(
        id=uuid.uuid4(),
        name="Other",
        slug="other",
        plan=OrgPlan.free,
        owner_user_id=uuid.uuid4(),
        created_at=NOW,
    )
    member = SimpleNamespace(
        role=MemberRole.member, status=MemberStatus.active, joined_at=NOW
    )
    export = build_account_export(user, [], [(org, member, [])], exported_at=NOW)
    assert export.organizations[0].is_owner is False


# ── Deletion guards (pure) ────────────────────────────────────────────────


def test_deletion_requires_matching_email():
    from app.services.account_service import (
        ConfirmationMismatchError,
        validate_deletion,
    )

    with pytest.raises(ConfirmationMismatchError):
        validate_deletion(
            _user(),
            confirm_email="someone-else@example.com",
            blocking_organization_slugs=[],
            other_super_admin_exists=True,
        )


def test_deletion_email_match_is_case_insensitive():
    from app.services.account_service import validate_deletion

    validate_deletion(
        _user(),
        confirm_email="  Person@Example.Com ",
        blocking_organization_slugs=[],
        other_super_admin_exists=True,
    )


def test_deletion_blocked_by_owned_workspace_with_other_members():
    from app.services.account_service import (
        AccountDeletionBlockedError,
        validate_deletion,
    )

    with pytest.raises(AccountDeletionBlockedError, match="acme"):
        validate_deletion(
            _user(),
            confirm_email="person@example.com",
            blocking_organization_slugs=["acme"],
            other_super_admin_exists=True,
        )


def test_deletion_blocked_for_last_super_admin_only():
    from app.database.models.user import UserRole
    from app.services.account_service import (
        AccountDeletionBlockedError,
        validate_deletion,
    )

    admin = _user(role=UserRole.super_admin)
    with pytest.raises(AccountDeletionBlockedError, match="super-admin"):
        validate_deletion(
            admin,
            confirm_email="person@example.com",
            blocking_organization_slugs=[],
            other_super_admin_exists=False,
        )
    # With another super-admin in place, deletion is allowed.
    validate_deletion(
        admin,
        confirm_email="person@example.com",
        blocking_organization_slugs=[],
        other_super_admin_exists=True,
    )


def test_delete_request_requires_typed_delete_word():
    from app.schemas.auth import DeleteAccountRequest

    with pytest.raises(ValidationError):
        DeleteAccountRequest(confirm_email="person@example.com", confirmation="delete")
    ok = DeleteAccountRequest(confirm_email="person@example.com", confirmation="DELETE")
    assert ok.confirmation == "DELETE"


# ── Route contract (no DB; service stubbed) ───────────────────────────────


@pytest.fixture
def account_client(monkeypatch):
    import server
    from app.database.session import get_db
    from app.middleware.jwt_auth import get_current_user_claims
    from app.services import account_service

    calls: dict = {}

    async def fake_export(session, auth_subject):
        calls["export_subject"] = auth_subject
        return account_service.build_account_export(_user(), [], [], exported_at=NOW)

    async def fake_delete(session, auth_subject, *, confirm_email):
        calls["delete_subject"] = auth_subject
        calls["confirm_email"] = confirm_email
        raise account_service.AccountDeletionBlockedError("blocked for test")

    # Route contract only: the identity stamp needs a real PG session,
    # which this stubbed fixture deliberately does not provide.
    from app.api.auth import routes as auth_routes

    async def fake_stamp(session):
        return None

    monkeypatch.setattr(auth_routes, "_stamp_identity_bootstrap", fake_stamp)
    monkeypatch.setattr(account_service, "export_account", fake_export)
    monkeypatch.setattr(account_service, "delete_account", fake_delete)

    async def fake_db() -> AsyncIterator[object]:
        yield SimpleNamespace(rollback=_noop)

    app = server.app
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "caller-subject"
    }
    app.dependency_overrides[get_db] = fake_db
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    yield client, calls
    app.dependency_overrides.pop(get_current_user_claims, None)
    app.dependency_overrides.pop(get_db, None)


async def _noop():
    return None


def test_export_route_uses_caller_subject_only(account_client):
    client, calls = account_client
    resp = client.get("/api/auth/account/export")
    assert resp.status_code == 200, resp.text
    assert calls["export_subject"] == "caller-subject"
    assert resp.json()["account"]["email"] == "person@example.com"


def test_delete_route_maps_blocked_to_409(account_client):
    client, calls = account_client
    resp = client.request(
        "DELETE",
        "/api/auth/account",
        json={"confirm_email": "person@example.com", "confirmation": "DELETE"},
    )
    assert resp.status_code == 409, resp.text
    assert calls["delete_subject"] == "caller-subject"
    assert calls["confirm_email"] == "person@example.com"


def test_delete_route_rejects_missing_confirmation_word(account_client):
    client, _calls = account_client
    resp = client.request(
        "DELETE",
        "/api/auth/account",
        json={"confirm_email": "person@example.com", "confirmation": "yes"},
    )
    assert resp.status_code == 422, resp.text


# ── Integration (live Postgres) ───────────────────────────────────────────


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator:
    from app.database import session as db_session_module
    from app.database.session import dispose_engine, init_engine

    await dispose_engine()
    init_engine()
    maker = db_session_module.AsyncSessionLocal
    assert maker is not None
    async with maker() as session:
        # Seed/assert as the service context: under the RLS cutover the
        # suite connects as non-owner oraone_app, and unstamped seeding
        # would violate the users policy. App sessions stamp themselves.
        from app.database.rls import stamp_service_context

        await stamp_service_context(session, reason="test_seed")
        yield session
        await session.rollback()
    await dispose_engine()


async def _seed_account(session, *, with_teammate: bool = False):
    """Create a user owning one org/project, optionally with a teammate."""
    from app.database.models.organization import Organization
    from app.database.models.organization_member import (
        MemberRole,
        MemberStatus,
        OrganizationMember,
    )
    from app.database.models.project import Project
    from app.database.models.signup_consent import SignupConsent
    from app.database.models.user import User

    suffix = uuid.uuid4().hex[:10]
    user = User(
        auth_subject=str(uuid.uuid4()),
        email=f"account-{suffix}@example.com",
        full_name="Account Tester",
        password_hash="hash",
        is_email_verified=True,
    )
    session.add(user)
    await session.flush()
    org = Organization(
        name="Account Test Org", slug=f"account-{suffix}", owner_user_id=user.id
    )
    session.add(org)
    await session.flush()
    session.add_all(
        [
            OrganizationMember(
                organization_id=org.id,
                user_id=user.id,
                role=MemberRole.owner,
                status=MemberStatus.active,
                joined_at=NOW,
            ),
            Project(
                organization_id=org.id,
                name="Main",
                slug="main",
                is_default=True,
            ),
            SignupConsent(
                user_id=user.id,
                document="terms",
                version="test",
                granted=True,
                recorded_at=NOW,
            ),
        ]
    )
    teammate = None
    if with_teammate:
        teammate = User(
            auth_subject=str(uuid.uuid4()),
            email=f"teammate-{suffix}@example.com",
            full_name="Teammate",
        )
        session.add(teammate)
        await session.flush()
        session.add(
            OrganizationMember(
                organization_id=org.id,
                user_id=teammate.id,
                role=MemberRole.member,
                status=MemberStatus.active,
                joined_at=NOW,
            )
        )
    await session.commit()
    return user, org, teammate


@REQUIRES_DB
@pytest.mark.asyncio
async def test_export_and_delete_round_trip(db_session):
    from sqlalchemy import select

    from app.database.models.organization import Organization
    from app.database.models.user import User, UserStatus
    from app.services import account_service

    user, org, _ = await _seed_account(db_session)
    original_email = user.email
    auth_subject = user.auth_subject
    user_id = user.id
    org_id = org.id
    org_slug = org.slug

    export = await account_service.export_account(db_session, auth_subject)
    assert export.account.email == original_email
    assert [o.slug for o in export.organizations] == [org_slug]
    assert export.organizations[0].projects[0].slug == "main"
    assert export.signup_consents[0].document == "terms"

    with pytest.raises(account_service.ConfirmationMismatchError):
        await account_service.delete_account(
            db_session, auth_subject, confirm_email="wrong@example.com"
        )
    await db_session.rollback()

    result = await account_service.delete_account(
        db_session, auth_subject, confirm_email=original_email
    )
    assert result.organizations_deleted == 1
    assert result.memberships_removed == 1

    deleted_user = await db_session.scalar(select(User).where(User.id == user_id))
    assert deleted_user.status == UserStatus.deleted
    assert deleted_user.email.endswith("@deleted.invalid")
    assert deleted_user.full_name is None
    assert deleted_user.password_hash is None
    deleted_org = await db_session.scalar(
        select(Organization).where(Organization.id == org_id)
    )
    assert deleted_org.deleted_at is not None

    # A deleted account can neither export nor delete again.
    with pytest.raises(account_service.AccountInactiveError):
        await account_service.export_account(db_session, auth_subject)


@REQUIRES_DB
@pytest.mark.asyncio
async def test_delete_blocked_while_teammate_remains(db_session):
    from app.services import account_service

    user, _org, _teammate = await _seed_account(db_session, with_teammate=True)
    with pytest.raises(account_service.AccountDeletionBlockedError):
        await account_service.delete_account(
            db_session, user.auth_subject, confirm_email=user.email
        )
    await db_session.rollback()
