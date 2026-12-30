"""GET /api/super-admin/contact-submissions — admin support inbox.

Public contact/demo/sales submissions (``POST /api/contact``) were stored
with no read path except the database or an optional notification email.
Only ``super_admin`` and ``admin`` platform roles may list them; the role is
re-checked server-side from the database row on every request (the real
``get_platform_admin`` dependency runs here).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


def _actor(role: str, **overrides):
    from app.database.models.user import UserRole, UserStatus

    fields = {
        "id": uuid.uuid4(),
        "email": f"{role}@example.test",
        "full_name": "Example Person",
        "role": UserRole(role),
        "status": UserStatus.active,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _submission(**overrides):
    fields = {
        "id": uuid.uuid4(),
        "name": "Example Visitor",
        "email": "visitor@example.test",
        "company": "Example Co",
        "message": "Please show me a demo.",
        "type": "demo",
        "created_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "ticket_status": "new",
        "assigned_to_user_id": None,
        "assigned_at": None,
        "status_changed_at": None,
        "status_changed_by_user_id": None,
        "resolution_note": None,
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
        sql = str(stmt)
        if "GROUP BY" in sql:
            # The by-status count query; one "new" row per listed submission.
            rows = [("new", self._total)] if self._total else []
            return SimpleNamespace(all=lambda: rows)
        if "FILTER" in sql:
            # The by-SLA aggregate: counts in SLA_STATES order. The listed
            # submission was received 2026-12-18 and is still new, so it
            # counts as breached against the 24-hour start target.
            counts = (self._total, 0, 0, 0, 0, 0)
            return SimpleNamespace(one=lambda: counts)
        return SimpleNamespace(all=lambda: [], one=lambda: (0,) * 6, first=lambda: None)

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
def test_contact_submissions_refuses_non_platform_admin_roles(make_client, role):
    session = _FakeSession(_actor(role), listed=[_submission()])
    response = make_client(session).get("/api/super-admin/contact-submissions")
    assert response.status_code == 403
    # Refused at the gate: the submissions query never ran.
    assert session.list_statement is None
    assert session.scalar_calls == 1


def test_contact_submissions_requires_a_token_subject(make_client):
    session = _FakeSession(_actor("super_admin"))
    response = make_client(session, claims={}).get(
        "/api/super-admin/contact-submissions"
    )
    assert response.status_code == 401


@pytest.mark.parametrize("role", ["super_admin", "admin"])
def test_contact_submissions_lists_for_platform_admins(make_client, role):
    row = _submission()
    session = _FakeSession(_actor(role), listed=[row], total=1)
    response = make_client(session).get(
        "/api/super-admin/contact-submissions?limit=10&offset=0&type=demo"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["limit"] == 10
    assert body["offset"] == 0
    assert len(body["items"]) == 1
    item = body["items"][0]
    sla = item.pop("sla")
    assert item == {
        "id": str(row.id),
        "name": "Example Visitor",
        "email": "visitor@example.test",
        "company": "Example Co",
        "message": "Please show me a demo.",
        "type": "demo",
        "created_at": "2026-12-18T00:00:00+00:00",
        "ticket_status": "new",
        "assigned_to_user_id": None,
        "assigned_at": None,
        "status_changed_at": None,
        "status_changed_by_user_id": None,
        "resolution_note": None,
    }
    # Still new well past the 24-hour start target. Age depends on the
    # wall clock, so only its shape is pinned here; the derivation
    # boundaries are pinned in test_support_ticket_sla.py.
    assert sla["state"] == "breached"
    assert sla["target"] == "start"
    assert sla["target_hours"] == 24
    assert sla["due_at"] == "2026-12-19T00:00:00+00:00"
    assert sla["age_hours"] > 24
    assert body["by_status"] == [
        {"status": "new", "count": 1},
        {"status": "in_progress", "count": 0},
        {"status": "resolved", "count": 0},
    ]
    assert body["by_sla"] == [
        {"state": "breached", "count": 1},
        {"state": "due_soon", "count": 0},
        {"state": "within_target", "count": 0},
        {"state": "met", "count": 0},
        {"state": "missed", "count": 0},
        {"state": "unknown", "count": 0},
    ]


def test_contact_submissions_accepts_an_sla_filter(make_client):
    session = _FakeSession(_actor("super_admin"), listed=[_submission()], total=1)
    response = make_client(session).get(
        "/api/super-admin/contact-submissions?sla=breached"
    )
    assert response.status_code == 200
    # The filter reaches the list query as a created_at bound.
    assert "created_at" in str(session.list_statement)


def test_contact_submissions_refuses_an_unknown_sla_filter(make_client):
    session = _FakeSession(_actor("super_admin"), listed=[_submission()])
    response = make_client(session).get(
        "/api/super-admin/contact-submissions?sla=overdue"
    )
    assert response.status_code == 422
    assert session.list_statement is None


def test_contact_submissions_empty_inbox_is_an_empty_page(make_client):
    session = _FakeSession(_actor("super_admin"), listed=[], total=0)
    response = make_client(session).get("/api/super-admin/contact-submissions")
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0
