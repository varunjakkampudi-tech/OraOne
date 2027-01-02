"""Security-event detail view (Super Admin section 8).

The query runs for real against in-memory SQLite copies of the
organization and security-event tables behind the async session
interface. The detail is read-only and payload-free: the event's
free-form description and metadata JSON are detection detail that
can carry payload content or secrets and must never appear in the
admin payload, a missing event is a 404, and an unreadable store is
a 503 rather than a false 404. Assignment is deliberately not
offered; only the detail view is built.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN202
    return "JSON"


from app.database.models.operations import SecurityEvent
from app.database.models.organization import Organization, OrgPlan
from app.services.platform_admin.operations import (
    SecurityEventUnavailable,
    get_security_event_detail,
)

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()
SECRET_PAYLOAD = "detection-payload-must-not-leak"


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        for model in (Organization, SecurityEvent):
            model.__table__.create(engine)
        self._session = Session(engine)
        self._session.add_all(rows)
        self._session.commit()
        self.info: dict = {}

    async def execute(self, stmt):
        return self._session.execute(stmt)

    async def scalar(self, stmt):
        return self._session.scalar(stmt)


class _UnreadableSession:
    """Every read fails, as when the security-event store is down."""

    info: dict = {}

    async def execute(self, stmt):
        raise RuntimeError("store unavailable")

    async def scalar(self, stmt):
        raise RuntimeError("store unavailable")


def _org(name: str = "Example Clinics") -> Organization:
    return Organization(
        id=uuid.uuid4(),
        name=name,
        slug=f"org-{uuid.uuid4().hex[:8]}",
        plan=OrgPlan.free,
        owner_user_id=uuid.uuid4(),
        settings={},
        created_at=NOW,
        updated_at=NOW,
    )


def _event(org: Organization | None = None, **overrides) -> SecurityEvent:
    fields = {
        "id": uuid.uuid4(),
        "organization_id": org.id if org else None,
        "user_id": uuid.uuid4(),
        "severity": "high",
        "event_type": "suspicious_activity",
        "title": "Repeated failed sign-ins",
        "description": f"flags=['x'] detail={SECRET_PAYLOAD}",
        "ip_address": "203.0.113.10",
        "user_agent": "ExampleBrowser/1.0",
        "meta": {"direction": "input", "token": SECRET_PAYLOAD},
        "status": "acknowledged",
        "acknowledged_at": NOW - timedelta(minutes=30),
        "acknowledged_by_user_id": ADMIN_ID,
        "created_at": NOW - timedelta(hours=1),
        "updated_at": NOW - timedelta(minutes=30),
    }
    fields.update(overrides)
    return SecurityEvent(**fields)


async def test_event_detail_returns_safe_fields_without_payloads():
    org = _org()
    event = _event(org)
    session = _SqliteBackedSession([org, event])

    detail = await get_security_event_detail(session, event.id, now=NOW)

    assert detail is not None
    assert detail["generated_at"] == NOW.isoformat()
    shown = detail["event"]
    assert shown["id"] == str(event.id)
    assert shown["severity"] == "high"
    assert shown["event_type"] == "suspicious_activity"
    assert shown["title"] == "Repeated failed sign-ins"
    assert shown["status"] == "acknowledged"
    assert shown["organization_id"] == str(org.id)
    assert shown["organization_name"] == "Example Clinics"
    assert shown["user_id"] == str(event.user_id)
    assert shown["ip_address"] == "203.0.113.10"
    assert shown["user_agent"] == "ExampleBrowser/1.0"
    assert shown["acknowledged_at"] == (NOW - timedelta(minutes=30)).isoformat()
    assert shown["acknowledged_by_user_id"] == str(ADMIN_ID)
    assert shown["resolved_at"] is None
    assert shown["resolved_by_user_id"] is None
    assert shown["resolution_note"] is None
    assert shown["created_at"] == (NOW - timedelta(hours=1)).isoformat()
    assert shown["updated_at"] == (NOW - timedelta(minutes=30)).isoformat()
    # Free-form detection detail never leaves the server.
    assert "description" not in shown
    assert "meta" not in shown
    assert SECRET_PAYLOAD not in str(detail)
    assert "not shown in the admin console" in detail["note"]
    assert "Assigning an event" in detail["note"]


async def test_platform_event_detail_has_honest_nulls():
    event = _event(
        None,
        user_id=None,
        ip_address=None,
        user_agent=None,
        status="resolved",
        resolved_at=NOW,
        resolved_by_user_id=ADMIN_ID,
        resolution_note="Source blocked at the edge.",
    )
    session = _SqliteBackedSession([event])

    detail = await get_security_event_detail(session, event.id, now=NOW)

    assert detail is not None
    shown = detail["event"]
    assert shown["organization_id"] is None
    assert shown["organization_name"] is None
    assert shown["user_id"] is None
    assert shown["ip_address"] is None
    assert shown["user_agent"] is None
    assert shown["status"] == "resolved"
    assert shown["resolved_by_user_id"] == str(ADMIN_ID)
    assert shown["resolution_note"] == "Source blocked at the edge."
    assert SECRET_PAYLOAD not in str(detail)


async def test_event_detail_missing_and_unreadable_are_distinct():
    org = _org()
    session = _SqliteBackedSession([org, _event(org)])
    assert await get_security_event_detail(session, uuid.uuid4(), now=NOW) is None

    with pytest.raises(SecurityEventUnavailable):
        await get_security_event_detail(
            _UnreadableSession(),
            uuid.uuid4(),
            now=NOW,  # type: ignore[arg-type]
        )


def test_event_detail_route_is_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    matches = [
        r
        for r in router.routes
        if getattr(r, "path", "") == "/api/super-admin/security/events/{event_id}"
        and "GET" in r.methods
    ]
    assert len(matches) == 1
    calls = [d.call for d in matches[0].dependant.dependencies]
    assert get_platform_admin in calls


async def test_event_detail_route_audits_reads_and_maps_errors():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import get_security_event_detail as route
    from app.database.models.user import UserRole
    from app.services import audit as audit_service

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    org = _org()
    event = _event(org)
    session = _SqliteBackedSession([org, event])

    audit_service._PENDING.clear()
    detail = await route(event.id, admin=admin, db=session)
    assert detail["event"]["id"] == str(event.id)
    assert SECRET_PAYLOAD not in str(detail)

    with pytest.raises(HTTPException) as missing:
        await route(uuid.uuid4(), admin=admin, db=session)
    assert missing.value.status_code == 404

    with pytest.raises(HTTPException) as unavailable:
        await route(event.id, admin=admin, db=_UnreadableSession())  # type: ignore[arg-type]
    assert unavailable.value.status_code == 503

    records = list(audit_service._PENDING)
    assert [(r["action"], r["resource"]) for r in records] == [
        ("read", "platform_security_event"),
        ("read", "platform_security_event"),
        ("read", "platform_security_event"),
    ]
    assert records[0]["meta"]["found"] is True
    assert records[1]["meta"]["found"] is False
    assert records[2]["meta"]["unavailable"] is True
    assert all(r["user_id"] == str(ADMIN_ID) for r in records)
    assert SECRET_PAYLOAD not in str(records)


# --------------------------------------------------------------------------- #
# HTTP authz: the real get_platform_admin dependency runs here.
# --------------------------------------------------------------------------- #
def _actor(role: str):
    from app.database.models.user import UserRole, UserStatus

    return SimpleNamespace(
        id=ADMIN_ID,
        email=f"{role}@example.test",
        full_name="Example Person",
        role=UserRole(role),
        status=UserStatus.active,
    )


class _ActorSession:
    """First ``scalar`` is the actor lookup; the detail query never runs."""

    def __init__(self, actor):
        self._actor = actor
        self.info: dict = {}
        self.scalar_calls = 0
        self.executed = []

    async def execute(self, stmt):
        self.executed.append(stmt)
        return SimpleNamespace(first=lambda: None)

    async def scalar(self, _stmt):
        self.scalar_calls += 1
        return self._actor


@pytest.fixture
def make_client():
    apps = []

    def _make(session, claims=None):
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
        apps.append(app)
        return TestClient(app, raise_server_exceptions=False)

    yield _make
    from app.database.session import get_db
    from app.middleware.jwt_auth import get_current_user_claims

    for app in apps:
        app.dependency_overrides.pop(get_current_user_claims, None)
        app.dependency_overrides.pop(get_db, None)


def test_event_detail_requires_a_token_subject(make_client):
    session = _ActorSession(_actor("super_admin"))
    response = make_client(session, claims={}).get(
        f"/api/super-admin/security/events/{uuid.uuid4()}"
    )
    assert response.status_code == 401
    assert session.scalar_calls == 0


@pytest.mark.parametrize("role", ["user", "manager"])
def test_event_detail_refuses_non_platform_admin_roles(make_client, role):
    session = _ActorSession(_actor(role))
    response = make_client(session).get(
        f"/api/super-admin/security/events/{uuid.uuid4()}"
    )
    assert response.status_code == 403
    # Refused at the gate: only the actor lookup ran.
    assert session.scalar_calls == 1
