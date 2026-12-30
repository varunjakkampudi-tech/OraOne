"""GET /api/super-admin/administrators — platform administrator directory.

Only ``super_admin`` and ``admin`` platform roles may read the directory;
the role is re-checked server-side from the database row on every request
(the real ``get_platform_admin`` dependency runs here). The query itself
admits only non-deleted ``super_admin``/``admin`` accounts — ordinary
users and managers can never appear, however many accounts exist — and
responses carry identity fields only, never credential or token material.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

SENSITIVE_FIELDS = {
    "password_hash",
    "auth_subject",
    "avatar_url",
    "deleted_at",
    "is_email_verified",
    "last_login_at",
    "created_at",
}


def _user(role: str, **overrides):
    from app.database.models.user import UserRole, UserStatus

    fields = {
        "id": uuid.uuid4(),
        "email": f"{role}@example.test",
        "full_name": "Example Person",
        "role": UserRole(role),
        "status": UserStatus.active,
        # Present on the row; must never reach the response.
        "password_hash": "argon2-hash-must-not-leak",
        "auth_subject": "subject-must-not-leak",
        "avatar_url": "https://example.test/avatar.png",
        "deleted_at": None,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


class _FakeSession:
    """First ``scalar`` is the actor lookup; the second is the count query."""

    def __init__(self, actor, listed=(), total=None):
        self._actor = actor
        self._listed = list(listed)
        self._total = len(self._listed) if total is None else total
        self.scalar_calls = 0
        self.list_statement = None
        self.info = {}
        self.executed = []

    async def execute(self, stmt):
        self.executed.append(stmt)
        return SimpleNamespace()

    async def scalar(self, _stmt):
        self.scalar_calls += 1
        return self._actor if self.scalar_calls == 1 else self._total

    async def scalars(self, stmt):
        self.list_statement = stmt
        return SimpleNamespace(all=lambda: list(self._listed))


def _client(session, claims=None):
    import server
    from app.database.session import get_db
    from app.middleware.jwt_auth import get_current_user_claims

    app = server.app
    app.dependency_overrides[get_current_user_claims] = lambda: (
        claims if claims is not None else {"sub": "actor-subject"}
    )

    async def _db():
        yield session

    app.dependency_overrides[get_db] = _db
    return app, TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def make_client():
    apps = []

    def _make(session, claims=None):
        app, client = _client(session, claims)
        apps.append(app)
        return client

    yield _make
    from app.database.session import get_db
    from app.middleware.jwt_auth import get_current_user_claims

    for app in apps:
        app.dependency_overrides.pop(get_current_user_claims, None)
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize("role", ["user", "manager"])
def test_administrators_refuses_non_platform_admin_roles(make_client, role):
    session = _FakeSession(_user(role), listed=[_user("admin")])
    response = make_client(session).get("/api/super-admin/administrators")
    assert response.status_code == 403
    # Refused at the gate: the directory query never ran.
    assert session.list_statement is None
    assert session.scalar_calls == 1


def test_administrators_refuses_suspended_admin_and_unknown_actor(make_client):
    from app.database.models.user import UserStatus

    suspended = _FakeSession(_user("admin", status=UserStatus.suspended))
    assert (
        make_client(suspended).get("/api/super-admin/administrators").status_code == 403
    )

    unknown = _FakeSession(None)
    assert (
        make_client(unknown).get("/api/super-admin/administrators").status_code == 403
    )


def test_administrators_requires_a_token_subject(make_client):
    session = _FakeSession(_user("super_admin"))
    response = make_client(session, claims={}).get("/api/super-admin/administrators")
    assert response.status_code == 401
    assert session.list_statement is None


@pytest.mark.parametrize("role", ["super_admin", "admin"])
def test_administrators_lists_only_platform_admins(make_client, role):
    from app.database.models.user import UserStatus

    listed = [
        _user("super_admin"),
        # Suspended administrators stay listed so existing ticket
        # assignees still resolve to a name.
        _user("admin", status=UserStatus.suspended),
    ]
    session = _FakeSession(_user(role), listed=listed, total=7)
    response = make_client(session).get(
        "/api/super-admin/administrators", params={"limit": 2, "offset": 4}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 7
    assert body["limit"] == 2
    assert body["offset"] == 4
    assert [item["role"] for item in body["items"]] == ["super_admin", "admin"]
    assert body["items"][1]["status"] == "suspended"
    for item in body["items"]:
        assert SENSITIVE_FIELDS.isdisjoint(item)
        assert set(item) == {"id", "email", "full_name", "role", "status"}
    assert "must-not-leak" not in response.text
    # Non-administrators are excluded in the query itself: the role
    # condition admits exactly the two platform-admin roles, soft-deleted
    # accounts are out, and pagination is applied in SQL.
    compiled = str(
        session.list_statement.compile(compile_kwargs={"literal_binds": True})
    )
    assert "users.role IN ('super_admin', 'admin')" in compiled
    assert "deleted_at IS NULL" in compiled
    assert "LIMIT 2" in compiled
    assert "OFFSET 4" in compiled


def test_administrators_search_matches_name_or_email(make_client):
    session = _FakeSession(_user("super_admin"), listed=[_user("admin")])
    response = make_client(session).get(
        "/api/super-admin/administrators", params={"q": "example"}
    )
    assert response.status_code == 200
    compiled = str(
        session.list_statement.compile(compile_kwargs={"literal_binds": True})
    )
    assert "lower(users.email) LIKE lower('%example%')" in compiled
    assert "lower(users.full_name) LIKE lower('%example%')" in compiled


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"offset": -1}])
def test_administrators_rejects_out_of_range_pagination(make_client, params):
    session = _FakeSession(_user("super_admin"))
    response = make_client(session).get(
        "/api/super-admin/administrators", params=params
    )
    assert response.status_code == 422
