"""GET /api/super-admin/users/{user_id} — per-user detail (section 3).

One account's identity, workspace memberships and usage summary for the
console. Usage is recorded per workspace, so totals cover the workspaces
the account is an active member of and are never attributed to the
person. Unknown or soft-deleted accounts answer 404, matching the users
list; credential and token material never leaves the server.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.database.models.organization import OrgPlan
from app.database.models.organization_member import MemberRole, MemberStatus
from app.database.models.user import UserRole, UserStatus
from app.services.platform_admin.user_controls import platform_user_detail

NOW = datetime(2026, 12, 30, 14, 10, tzinfo=timezone.utc)
ACTOR_ID = uuid.uuid4()


def _user(**overrides):
    fields = {
        "id": uuid.uuid4(),
        "email": "person@example.test",
        "full_name": "Example Person",
        "role": UserRole.user,
        "status": UserStatus.active,
        "is_email_verified": True,
        "last_login_at": NOW,
        "created_at": NOW,
        "deleted_at": None,
        # Present on the row; must never reach the response.
        "password_hash": "argon2-hash-must-not-leak",
        "auth_subject": "subject-must-not-leak",
        "avatar_url": "https://example.test/avatar.png",
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _org(owner_id, name="Example Workspace", **overrides):
    fields = {
        "id": uuid.uuid4(),
        "name": name,
        "slug": name.lower().replace(" ", "-"),
        "plan": OrgPlan.free,
        "owner_user_id": owner_id,
        "created_at": NOW,
        "deleted_at": None,
        # Present on the row; workspace settings never leave the server.
        "settings": {"secret": "settings-must-not-leak"},
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _member(user_id, org_id, role="owner", status="active", **overrides):
    fields = {
        "id": uuid.uuid4(),
        "organization_id": org_id,
        "user_id": user_id,
        "role": MemberRole(role),
        "status": MemberStatus(status),
        "joined_at": NOW,
        "created_at": NOW,
        "deleted_at": None,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


class _FakeSession:
    """Queued results in the service's query order.

    ``scalar``: account, owned workspaces, agents, conversations.
    ``execute``: membership rows, status counts, usage totals, then
    per-workspace usage (only when memberships are listed).
    """

    def __init__(self, scalars=(), executes=()):
        self._scalars = list(scalars)
        self._executes = list(executes)
        self.info: dict = {}
        self.scalar_statements = []
        self.execute_statements = []

    async def scalar(self, stmt):
        self.scalar_statements.append(stmt)
        return self._scalars.pop(0) if self._scalars else None

    async def execute(self, stmt):
        self.execute_statements.append(stmt)
        rows = self._executes.pop(0) if self._executes else []
        return SimpleNamespace(all=lambda: list(rows))


def _detail_session(user):
    owned = _org(user.id, "Alpha Workspace")
    invited = _org(uuid.uuid4(), "Beta Workspace")
    rows = [
        (owned, _member(user.id, owned.id), "trialing"),
        (
            invited,
            _member(user.id, invited.id, role="member", status="invited"),
            None,
        ),
    ]
    return (
        _FakeSession(
            scalars=[user, 1, 3, 9],
            executes=[
                rows,
                [("active", 1), ("invited", 1), ("removed", 2)],
                [("ai_messages", 42), ("workflow_runs", 5)],
                [(owned.id, "ai_messages", 42), (owned.id, "workflow_runs", 5)],
            ],
        ),
        owned,
        invited,
    )


async def test_detail_returns_identity_memberships_and_usage():
    user = _user()
    session, owned, invited = _detail_session(user)

    data = await platform_user_detail(session, user.id)

    assert data is not None
    assert set(data["user"]) == {
        "id",
        "email",
        "full_name",
        "role",
        "status",
        "is_email_verified",
        "last_login_at",
        "created_at",
    }
    assert data["summary"] == {
        "workspaces": 4,
        "owned_workspaces": 1,
        "active_memberships": 1,
        "invited_memberships": 1,
        "removed_memberships": 2,
        "agents": 3,
        "conversations": 9,
    }
    assert data["memberships_total"] == 4
    assert data["memberships_truncated"] is True
    assert data["usage"] == [
        {"metric": "ai_messages", "value": 42},
        {"metric": "workflow_runs", "value": 5},
    ]
    first, second = data["memberships"]
    assert first["organization_id"] == str(owned.id)
    assert first["is_owner"] is True
    assert first["member_role"] == "owner"
    assert first["member_status"] == "active"
    assert first["plan"] == "free"
    assert first["subscription_status"] == "trialing"
    assert first["usage"] == data["usage"]
    assert second["organization_id"] == str(invited.id)
    assert second["is_owner"] is False
    assert second["member_status"] == "invited"
    assert second["subscription_status"] is None
    assert second["usage"] == []
    assert "must-not-leak" not in str(data)


async def test_detail_for_account_without_workspaces_is_empty_not_invented():
    user = _user()
    session = _FakeSession(scalars=[user, 0, 0, 0], executes=[[], [], []])

    data = await platform_user_detail(session, user.id)

    assert data is not None
    assert data["memberships"] == []
    assert data["memberships_total"] == 0
    assert data["memberships_truncated"] is False
    assert data["usage"] == []
    assert data["summary"]["workspaces"] == 0
    # No per-workspace usage query runs when nothing is listed.
    assert len(session.execute_statements) == 3


@pytest.mark.parametrize("missing", ["unknown", "soft_deleted"])
async def test_detail_returns_none_for_unknown_or_soft_deleted(missing):
    # The account query itself excludes soft-deleted rows, so both cases
    # resolve to no row; pin that exclusion in the compiled statement.
    session = _FakeSession(scalars=[None])
    assert await platform_user_detail(session, uuid.uuid4()) is None
    compiled = str(session.scalar_statements[0].compile())
    assert "deleted_at IS NULL" in compiled
    # Nothing else is queried for a missing account.
    assert session.execute_statements == []
    assert len(session.scalar_statements) == 1


def _context():
    from app.api.super_admin.deps import PlatformAdminContext

    return PlatformAdminContext(
        user_id=ACTOR_ID,
        auth_subject="actor-subject",
        email="actor@example.test",
        full_name="Example Actor",
        role=UserRole.super_admin,
    )


def test_detail_route_is_platform_admin_gated():
    from app.api.super_admin.customers import router
    from app.api.super_admin.deps import get_platform_admin

    matches = [
        route
        for route in router.routes
        if getattr(route, "path", "") == "/api/super-admin/users/{user_id}"
        and "GET" in route.methods
    ]
    assert len(matches) == 1
    assert get_platform_admin in [d.call for d in matches[0].dependant.dependencies]


async def test_detail_route_audits_the_read():
    from app.api.super_admin.customers import get_platform_user_detail
    from app.services import audit as audit_service

    user = _user()
    session, _, _ = _detail_session(user)
    audit_service._PENDING.clear()

    data = await get_platform_user_detail(user.id, admin=_context(), db=session)

    assert data["user"]["id"] == str(user.id)
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["resource"] == "platform_user"
    assert records[0]["resource_id"] == str(user.id)
    assert "must-not-leak" not in str(records)


async def test_detail_route_answers_404_for_missing_account():
    from app.api.super_admin.customers import get_platform_user_detail
    from app.services import audit as audit_service

    audit_service._PENDING.clear()
    with pytest.raises(HTTPException) as exc:
        await get_platform_user_detail(
            uuid.uuid4(), admin=_context(), db=_FakeSession(scalars=[None])
        )
    assert exc.value.status_code == 404
    assert exc.value.detail == "User not found."
    assert list(audit_service._PENDING) == []
