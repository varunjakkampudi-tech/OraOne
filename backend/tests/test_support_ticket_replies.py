"""Support-ticket reply drafts (Super Admin section 4).

A platform administrator can compose and record a reply draft against
a contact/demo/sales ticket and read the draft history back. Nothing
is sent: the only configured Resend sender is the sign-in code
identity, and sending customer replies from it needs an owner
decision on the support sender identity first. Every draft therefore
carries ``status: draft`` and ``delivery: not_sent``, the endpoints
are platform-admin only (401 signed out, 403 ordinary account), and
the audit record carries ids and lengths only, never draft text.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.database.models.contact import (
    ContactSubmission,
    SupportTicketReply,
    SupportTicketReplyStatus,
)
from app.database.models.user import UserRole, UserStatus
from app.services.platform_admin.support import (
    REPLY_BODY_MAX_LENGTH,
    REPLY_SUBJECT_MAX_LENGTH,
    SupportTicketNotFound,
    SupportTicketReplyError,
    create_support_ticket_reply,
    list_support_ticket_replies,
    support_ticket_reply_dict,
)

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 31, 18, 10, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()


def _ticket(**overrides) -> ContactSubmission:
    fields = {
        "id": uuid.uuid4(),
        "name": "Example Visitor",
        "email": "visitor@example.test",
        "company": "Example Co",
        "message": "Please show me a demo.",
        "type": "demo",
        "ticket_status": "in_progress",
        "created_at": NOW - timedelta(hours=2),
    }
    fields.update(overrides)
    return ContactSubmission(**fields)


def _reply(ticket_id, *, minutes=0, **overrides) -> SupportTicketReply:
    fields = {
        "id": uuid.uuid4(),
        "ticket_id": ticket_id,
        "subject": "Re: your demo request",
        "body": "Thanks for writing in.",
        "status": SupportTicketReplyStatus.DRAFT,
        "author_user_id": ADMIN_ID,
        "created_at": NOW + timedelta(minutes=minutes),
        "updated_at": NOW + timedelta(minutes=minutes),
    }
    fields.update(overrides)
    return SupportTicketReply(**fields)


class _FakeSession:
    """In-memory session resolving selects by bound id, like the
    workflow suite; ``add`` simulates the database defaults."""

    def __init__(self, tickets=(), replies=()):
        self.tickets = {row.id: row for row in tickets}
        self.replies = list(replies)
        self.added = []
        self.info: dict = {}
        self.commits = 0
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        for row_id, row in self.tickets.items():
            if row_id in values:
                return row
        return None

    async def scalars(self, stmt):
        values = list(stmt.compile().params.values())
        rows = [row for row in self.replies if row.ticket_id in values]
        rows.sort(key=lambda row: (row.created_at, str(row.id)), reverse=True)
        return SimpleNamespace(all=lambda: rows)

    def add(self, row):
        if row.id is None:
            row.id = uuid.uuid4()
        if row.created_at is None:
            row.created_at = NOW
        if row.updated_at is None:
            row.updated_at = NOW
        self.added.append(row)
        self.replies.append(row)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        return None

    async def refresh(self, _row):
        return None


# --------------------------------------------------------------------------- #
# Service: record and list drafts, send nothing
# --------------------------------------------------------------------------- #
async def test_create_records_a_trimmed_draft_and_sends_nothing():
    ticket = _ticket()
    session = _FakeSession([ticket])

    row = await create_support_ticket_reply(
        session,
        ticket.id,
        author_user_id=ADMIN_ID,
        subject="  Re: your demo request  ",
        body="  Thanks for writing in. We will call you tomorrow.  ",
    )

    assert row.ticket_id == ticket.id
    assert row.subject == "Re: your demo request"
    assert row.body == "Thanks for writing in. We will call you tomorrow."
    assert row.status == "draft"
    assert row.author_user_id == ADMIN_ID
    assert session.commits == 1

    payload = support_ticket_reply_dict(row)
    assert payload["status"] == "draft"
    # The honest delivery state: recorded, not sent.
    assert payload["delivery"] == "not_sent"
    assert payload["ticket_id"] == str(ticket.id)
    assert payload["author_user_id"] == str(ADMIN_ID)


async def test_create_unknown_ticket_writes_nothing():
    session = _FakeSession()
    with pytest.raises(SupportTicketNotFound):
        await create_support_ticket_reply(
            session,
            uuid.uuid4(),
            author_user_id=ADMIN_ID,
            subject="Re: hello",
            body="Hello.",
        )
    assert session.added == []
    assert session.commits == 0


@pytest.mark.parametrize(
    ("subject", "body"),
    [
        ("", "Hello."),
        ("   ", "Hello."),
        ("Re: hello", ""),
        ("Re: hello", "   "),
        ("x" * (REPLY_SUBJECT_MAX_LENGTH + 1), "Hello."),
        ("Re: hello", "x" * (REPLY_BODY_MAX_LENGTH + 1)),
    ],
)
async def test_create_refuses_empty_or_overlong_drafts(subject, body):
    ticket = _ticket()
    session = _FakeSession([ticket])
    with pytest.raises(SupportTicketReplyError):
        await create_support_ticket_reply(
            session, ticket.id, author_user_id=ADMIN_ID, subject=subject, body=body
        )
    assert session.added == []
    assert session.commits == 0


async def test_list_returns_only_this_tickets_drafts_newest_first():
    ticket = _ticket()
    other = _ticket()
    older = _reply(ticket.id, minutes=0, subject="First draft")
    newer = _reply(ticket.id, minutes=30, subject="Second draft")
    foreign = _reply(other.id, minutes=60, subject="Other ticket")
    session = _FakeSession([ticket, other], replies=[older, newer, foreign])

    rows = await list_support_ticket_replies(session, ticket.id)
    assert [row.subject for row in rows] == ["Second draft", "First draft"]


async def test_list_unknown_ticket_is_not_an_empty_list():
    session = _FakeSession()
    with pytest.raises(SupportTicketNotFound):
        await list_support_ticket_replies(session, uuid.uuid4())


# --------------------------------------------------------------------------- #
# Routes: gating, status codes, audit without draft text
# --------------------------------------------------------------------------- #
def test_reply_routes_are_platform_admin_gated():
    from app.api.super_admin.customers import router
    from app.api.super_admin.deps import get_platform_admin

    path = "/api/super-admin/contact-submissions/{ticket_id}/replies"
    for method in ("GET", "POST"):
        matches = [
            r
            for r in router.routes
            if getattr(r, "path", "") == path and method in r.methods
        ]
        assert len(matches) == 1, (path, method)
        assert get_platform_admin in [d.call for d in matches[0].dependant.dependencies]


def _admin_context():
    from app.api.super_admin.deps import PlatformAdminContext

    return PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )


def _request():
    return SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={})


async def test_post_route_records_draft_and_audits_without_text():
    from app.api.super_admin.customers import (
        SupportTicketReplyIn,
        post_support_ticket_reply,
    )
    from app.services import audit as audit_service

    ticket = _ticket()
    session = _FakeSession([ticket])
    audit_service._PENDING.clear()

    result = await post_support_ticket_reply(
        ticket.id,
        SupportTicketReplyIn(
            subject="Re: your demo request",
            body="A private draft sentence.",
        ),
        _request(),
        admin=_admin_context(),
        db=session,
    )
    assert result["reply"]["status"] == "draft"
    assert result["reply"]["delivery"] == "not_sent"
    assert result["reply"]["body"] == "A private draft sentence."

    records = list(audit_service._PENDING)
    assert len(records) == 1
    record = records[0]
    assert record["action"] == "create"
    assert record["resource"] == "support_ticket_reply"
    assert record["resource_id"] == result["reply"]["id"]
    assert record["user_id"] == str(ADMIN_ID)
    assert record["meta"]["ticket_id"] == str(ticket.id)
    assert record["meta"]["delivery"] == "not_sent"
    assert record["meta"]["body_length"] == len("A private draft sentence.")
    # Draft text never enters the audit record.
    assert "private draft" not in str(record)
    assert "demo request" not in str(record)


async def test_route_status_codes_for_unknown_ticket_and_empty_draft():
    from app.api.super_admin.customers import (
        SupportTicketReplyIn,
        get_support_ticket_replies,
        post_support_ticket_reply,
    )

    with pytest.raises(HTTPException) as exc:
        await get_support_ticket_replies(
            uuid.uuid4(), admin=_admin_context(), db=_FakeSession()
        )
    assert exc.value.status_code == 404

    ticket = _ticket()
    with pytest.raises(HTTPException) as exc:
        await post_support_ticket_reply(
            ticket.id,
            SupportTicketReplyIn(subject="Re: hello", body="   "),
            _request(),
            admin=_admin_context(),
            db=_FakeSession([ticket]),
        )
    assert exc.value.status_code == 422

    with pytest.raises(HTTPException) as exc:
        await post_support_ticket_reply(
            uuid.uuid4(),
            SupportTicketReplyIn(subject="Re: hello", body="Hello."),
            _request(),
            admin=_admin_context(),
            db=_FakeSession(),
        )
    assert exc.value.status_code == 404


def test_reply_schema_is_length_bounded():
    from pydantic import ValidationError

    from app.api.super_admin.customers import SupportTicketReplyIn

    with pytest.raises(ValidationError):
        SupportTicketReplyIn(subject="x" * 201, body="Hello.")
    with pytest.raises(ValidationError):
        SupportTicketReplyIn(subject="Re: hello", body="x" * 5001)


# --------------------------------------------------------------------------- #
# HTTP gate: 401 signed out, 403 ordinary account (real dependency)
# --------------------------------------------------------------------------- #
class _ActorSession:
    """First ``scalar`` is the actor lookup in the admin dependency."""

    def __init__(self, actor):
        self._actor = actor
        self.info: dict = {}
        # SQLite dialect: the RLS stamp records context only, no SQL.
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    async def scalar(self, _stmt):
        return self._actor


def _actor(role: str):
    return SimpleNamespace(
        id=uuid.uuid4(),
        email=f"{role}@example.test",
        full_name="Example Person",
        role=UserRole(role),
        status=UserStatus.active,
    )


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


def _call(client, method, url):
    if method == "post":
        return client.post(url, json={"subject": "Re: hello", "body": "Hello."})
    return client.get(url)


@pytest.mark.parametrize("method", ["get", "post"])
def test_reply_endpoints_require_a_token_subject(make_client, method):
    client = make_client(_ActorSession(_actor("super_admin")), claims={})
    url = f"/api/super-admin/contact-submissions/{uuid.uuid4()}/replies"
    response = _call(client, method, url)
    assert response.status_code == 401


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize("role", ["user", "manager"])
def test_reply_endpoints_refuse_non_platform_admin_roles(make_client, method, role):
    client = make_client(_ActorSession(_actor(role)))
    url = f"/api/super-admin/contact-submissions/{uuid.uuid4()}/replies"
    response = _call(client, method, url)
    assert response.status_code == 403


# --------------------------------------------------------------------------- #
# Migration shape
# --------------------------------------------------------------------------- #
def test_migration_0100_shape():
    path = BACKEND / "alembic" / "versions" / "20261231_0100_support_ticket_replies.py"
    spec = importlib.util.spec_from_file_location("migration_0100", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0100_support_ticket_replies"
    assert module.down_revision == "0099_data_subject_requests"
    assert module.GLOBAL_TABLES == ("support_ticket_replies",)
    assert module.SERVICE_ONLY_TABLES == ("support_ticket_replies",)
    source = path.read_text(encoding="utf-8")
    # Service-only RLS with FORCE and the explicit app grant.
    assert "ENABLE ROW LEVEL SECURITY" in source
    assert "FORCE ROW LEVEL SECURITY" in source
    assert "CREATE POLICY tenant_isolation" in source
    assert "app.bypass_rls" in source
    assert "GRANT SELECT, INSERT, UPDATE, DELETE" in source
    # Draft is the only state until a sending slice widens it.
    assert "status IN ('draft')" in source
    assert 'ondelete="CASCADE"' in source
