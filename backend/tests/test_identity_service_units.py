"""Unit tests for identity provisioning (``app.services.identity_service``).

Repositories are replaced with in-memory stubs: these tests pin the
service-level decisions (disabled accounts, workspace naming, owner vs
member membership, first-project seeding) without a database.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.database.models.organization import OrgPlan
from app.database.models.organization_member import MemberRole
from app.database.models.project import Project, ProjectStatus
from app.database.models.user import UserStatus
from app.services.identity_service import (
    IdentityAccountDisabledError,
    IdentityService,
    _derive_workspace_display,
)

UUID_SHAPED = "123e4567-e89b-12d3-a456-426614174000"


# ---------------------------------------------------------------------------
# Workspace display-name derivation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("full_name", "given_name", "email", "expected"),
    [
        ("Ada Lovelace", "Grace", "ada@example.com", "Ada"),
        ("  ada   Lovelace  ", None, "ada@example.com", "Ada"),
        ("ADA Lovelace", None, "ada@example.com", "ADA"),
        ("Madonna", None, "ada@example.com", "Madonna"),
        ("Mary-Jane Watson", None, "ada@example.com", "Mary-Jane"),
        (None, "grace", "ada@example.com", "Grace"),
        ("", "  grace  ", "ada@example.com", "Grace"),
        ("   ", "Grace", "ada@example.com", "Grace"),
        (None, None, "ada@example.com", "Ada"),
        (None, None, "ADA@example.com", "ADA"),
        (None, None, "ada.lovelace@example.com", "Ada.lovelace"),
        # UUID-shaped candidates (leaked auth subjects) are never displayed.
        (UUID_SHAPED, "Grace", "ada@example.com", "Grace"),
        (UUID_SHAPED.upper(), None, "ada@example.com", "Ada"),
        (None, UUID_SHAPED, "ada@example.com", "Ada"),
        (None, None, f"{UUID_SHAPED}@example.com", "My"),
        # Degenerate inputs fall back to a neutral display name.
        (None, None, "not-an-email", "My"),
        (None, None, "@example.com", "My"),
        (None, None, "", "My"),
        ("", "", "", "My"),
    ],
)
def test_derive_workspace_display(full_name, given_name, email, expected):
    assert (
        _derive_workspace_display(
            full_name=full_name, given_name=given_name, email=email
        )
        == expected
    )


def test_derive_workspace_display_uuid_first_token_falls_through():
    # A UUID as the first token of the full name is rejected as a whole;
    # derivation continues with the next candidate instead of leaking it.
    assert (
        _derive_workspace_display(
            full_name=f"{UUID_SHAPED} Lovelace",
            given_name="Grace",
            email="ada@example.com",
        )
        == "Grace"
    )


# ---------------------------------------------------------------------------
# upsert_identity with stub repositories
# ---------------------------------------------------------------------------


class _FakeSession:
    def __init__(self) -> None:
        self.added: list = []
        self.flushes = 0

    def add(self, obj) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        self.flushes += 1
        for obj in self.added:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()


class _StubUsers:
    def __init__(self, existing, upserted) -> None:
        self.existing = existing
        self.upserted = upserted
        self.upsert_calls: list[dict] = []

    async def get_by_auth_subject(self, auth_subject):
        return self.existing

    async def upsert_identity(self, **kwargs):
        self.upsert_calls.append(kwargs)
        return self.upserted


class _StubOrgs:
    def __init__(self, orgs) -> None:
        self.orgs = orgs
        self.slug_bases: list[str] = []

    async def list_for_user(self, user_id):
        return list(self.orgs)

    async def ensure_unique_slug(self, base):
        self.slug_bases.append(base)
        return f"{base}-2"


class _StubMembers:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def ensure_membership(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(**kwargs)


def _user(*, status=UserStatus.active):
    return SimpleNamespace(id=uuid.uuid4(), status=status)


def _service(*, existing=None, upserted=None, orgs=()):
    session = _FakeSession()
    svc = IdentityService(session)  # type: ignore[arg-type]
    svc.users = _StubUsers(existing, upserted)  # type: ignore[assignment]
    svc.orgs = _StubOrgs(orgs)  # type: ignore[assignment]
    svc.members = _StubMembers()  # type: ignore[assignment]
    return svc, session


async def test_new_user_gets_personal_workspace_and_first_project():
    user = _user()
    svc, session = _service(existing=None, upserted=user)

    result = await svc.upsert_identity(
        auth_subject="subject-new",
        email="ada@example.com",
        full_name="Ada Lovelace",
        given_name="Ada",
        avatar_url="https://example.com/avatar.png",
    )

    assert result.is_new_user is True
    assert result.user is user
    # given_name shapes the workspace name only; it is not persisted on
    # the user row through this path.
    assert svc.users.upsert_calls == [
        {
            "auth_subject": "subject-new",
            "email": "ada@example.com",
            "full_name": "Ada Lovelace",
            "avatar_url": "https://example.com/avatar.png",
        }
    ]
    assert svc.orgs.slug_bases == ["Ada-workspace"]
    organization = result.organization
    assert organization.name == "Ada's Workspace"
    assert organization.slug == "Ada-workspace-2"
    assert organization.plan is OrgPlan.free
    assert organization.owner_user_id == user.id

    projects = [obj for obj in session.added if isinstance(obj, Project)]
    assert len(projects) == 1
    project = projects[0]
    assert project.organization_id == organization.id
    assert project.name == "First Project"
    assert project.slug == "first-project"
    assert project.is_default is True
    assert project.status is ProjectStatus.active
    assert project.created_by_user_id == user.id

    assert svc.members.calls == [
        {
            "organization_id": organization.id,
            "user_id": user.id,
            "role": MemberRole.owner,
        }
    ]
    assert result.membership.role is MemberRole.owner


async def test_existing_user_without_org_still_gets_workspace():
    user = _user()
    svc, _session = _service(existing=user, upserted=user, orgs=())

    result = await svc.upsert_identity(
        auth_subject="subject-existing", email="grace@example.com"
    )

    assert result.is_new_user is False
    assert result.organization.name == "Grace's Workspace"
    assert result.organization.owner_user_id == user.id
    assert svc.members.calls[0]["role"] is MemberRole.owner


@pytest.mark.parametrize("status", [UserStatus.suspended, UserStatus.deleted])
async def test_disabled_account_cannot_provision_or_reenter(status):
    user = _user(status=status)
    svc, session = _service(existing=user, upserted=user)

    with pytest.raises(IdentityAccountDisabledError):
        await svc.upsert_identity(
            auth_subject="subject-disabled", email="ada@example.com"
        )

    # Nothing is refreshed, created, or joined for a disabled account.
    assert svc.users.upsert_calls == []
    assert svc.members.calls == []
    assert session.added == []


async def test_owned_legacy_workspace_name_is_migrated():
    user = _user()
    org = SimpleNamespace(id=uuid.uuid4(), name="Ada Workspace", owner_user_id=user.id)
    svc, session = _service(existing=user, upserted=user, orgs=[org])

    result = await svc.upsert_identity(
        auth_subject="subject-existing",
        email="ada@example.com",
        full_name="Ada Lovelace",
    )

    assert result.organization is org
    assert org.name == "Ada's Workspace"
    assert result.is_new_user is False
    assert session.added == []
    assert svc.members.calls[0]["role"] is MemberRole.owner


async def test_owned_current_workspace_name_is_untouched():
    user = _user()
    org = SimpleNamespace(
        id=uuid.uuid4(), name="Analytical Engines", owner_user_id=user.id
    )
    svc, _session = _service(existing=user, upserted=user, orgs=[org])

    result = await svc.upsert_identity(
        auth_subject="subject-existing",
        email="ada@example.com",
        full_name="Ada Lovelace",
    )

    assert result.organization.name == "Analytical Engines"


async def test_member_org_is_not_renamed_by_a_non_owner_login():
    # The legacy-name migration must only touch a workspace the caller
    # owns; a member signing in must not rename someone else's org just
    # because its name matches the legacy pattern for their display name.
    user = _user()
    org = SimpleNamespace(
        id=uuid.uuid4(), name="Ada Workspace", owner_user_id=uuid.uuid4()
    )
    svc, _session = _service(existing=user, upserted=user, orgs=[org])

    result = await svc.upsert_identity(
        auth_subject="subject-existing",
        email="ada@example.com",
        full_name="Ada Lovelace",
    )

    assert result.organization is org
    assert org.name == "Ada Workspace"
    assert svc.members.calls[0]["role"] is MemberRole.member


async def test_existing_org_login_creates_no_project_or_org():
    user = _user()
    org = SimpleNamespace(
        id=uuid.uuid4(), name="Shared Workspace", owner_user_id=uuid.uuid4()
    )
    svc, session = _service(existing=user, upserted=user, orgs=[org])

    await svc.upsert_identity(auth_subject="subject-existing", email="ada@example.com")

    assert session.added == []
    assert svc.orgs.slug_bases == []
