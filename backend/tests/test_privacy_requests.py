"""Data-subject request queue (Super Admin section 9).

Covers recording a request with the internal 30-day target derived
server-side, validation failing closed, the
received → identity_verification → in_progress → completed workflow
(identity verification cannot be skipped, closing requires a note,
repeats idempotent, reopen returns to the right state), assignment
restricted to active platform administrators, queue counts/overdue
derivation, platform-admin gating and audit logging without
requester details, and the migration/RLS shape. Create/list SQL
runs for real against in-memory SQLite; transitions use the
fake-session pattern of the support-ticket suite.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.models.privacy_request import DataSubjectRequest
from app.database.models.user import User, UserRole, UserStatus
from app.services.platform_admin.privacy_requests import (
    PrivacyRequestAssigneeError,
    PrivacyRequestNotFound,
    PrivacyRequestTransitionError,
    PrivacyRequestValidationError,
    assign_privacy_request,
    create_privacy_request,
    list_privacy_requests,
    privacy_request_dict,
    privacy_request_due_state,
    transition_privacy_request,
)

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 31, 10, 10, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()
OTHER_ADMIN_ID = uuid.uuid4()


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        User.__table__.create(engine)
        DataSubjectRequest.__table__.create(engine)
        self._session = Session(engine)
        self._session.add_all(rows)
        self._session.commit()
        self.info: dict = {}

    async def execute(self, stmt):
        return self._session.execute(stmt)

    async def scalar(self, stmt):
        return self._session.scalar(stmt)

    async def scalars(self, stmt):
        return self._session.scalars(stmt)

    def add(self, row):
        self._session.add(row)

    async def commit(self):
        self._session.commit()

    async def refresh(self, row):
        self._session.refresh(row)


def _request(status="received", **overrides) -> DataSubjectRequest:
    fields = {
        "id": uuid.uuid4(),
        "request_type": "deletion",
        "status": status,
        "source": "email",
        "requester_email": "person@example.test",
        "requester_name": "Example Person",
        "summary": "Asked to delete their account and data.",
        "received_at": NOW - timedelta(days=2),
        "due_at": NOW + timedelta(days=28),
        "created_at": NOW - timedelta(days=2),
    }
    fields.update(overrides)
    return DataSubjectRequest(**fields)


def _user(user_id, role="admin", status="active", deleted_at=None):
    return SimpleNamespace(
        id=user_id,
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole(role),
        status=UserStatus(status),
        deleted_at=deleted_at,
    )


class _FakeSession:
    """In-memory session resolving locked selects by bound id."""

    def __init__(self, rows=()):
        self.rows = {row.id: row for row in rows}
        self.info: dict = {}
        self.commits = 0

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        for row_id, row in self.rows.items():
            if row_id in values:
                return row
        return None

    async def commit(self):
        self.commits += 1

    async def refresh(self, _row):
        return None


# --------------------------------------------------------------------------- #
# Recording + validation
# --------------------------------------------------------------------------- #
async def test_create_derives_internal_due_target_and_normalises_email():
    session = _SqliteBackedSession()
    received = NOW - timedelta(days=5)
    row = await create_privacy_request(
        session,
        request_type="export",
        source="contact_form",
        requester_email="  Person@Example.Test ",
        requester_name="  Example Person ",
        summary="  Asked for a copy of their data. ",
        received_at=received,
        actor_user_id=ADMIN_ID,
        now=NOW,
    )
    assert row.status == "received"
    assert row.requester_email == "person@example.test"
    assert row.requester_name == "Example Person"
    assert row.summary == "Asked for a copy of their data."
    assert row.received_at.replace(tzinfo=timezone.utc) == received
    assert row.due_at.replace(tzinfo=timezone.utc) == received + timedelta(days=30)
    assert row.created_by_user_id == ADMIN_ID


@pytest.mark.parametrize(
    "overrides",
    [
        {"request_type": "everything"},
        {"source": "public_form"},
        {"requester_email": "not-an-email"},
        {"summary": "   "},
        {"received_at": NOW + timedelta(hours=1)},
    ],
)
async def test_create_validation_fails_closed(overrides):
    session = _SqliteBackedSession()
    payload = {
        "request_type": "access",
        "source": "email",
        "requester_email": "person@example.test",
        "summary": "Asked what data is held.",
        "actor_user_id": ADMIN_ID,
        "now": NOW,
    }
    payload.update(overrides)
    with pytest.raises(PrivacyRequestValidationError):
        await create_privacy_request(session, **payload)
    listing = await list_privacy_requests(session, now=NOW)
    assert listing["total"] == 0


async def test_create_with_unknown_subject_account_is_refused():
    session = _SqliteBackedSession()
    with pytest.raises(PrivacyRequestValidationError, match="does not exist"):
        await create_privacy_request(
            session,
            request_type="deletion",
            source="email",
            requester_email="person@example.test",
            summary="Asked to delete their account.",
            subject_user_id=uuid.uuid4(),
            actor_user_id=ADMIN_ID,
            now=NOW,
        )


# --------------------------------------------------------------------------- #
# Queue listing
# --------------------------------------------------------------------------- #
async def test_list_counts_overdue_and_orders_oldest_due_first():
    overdue = _request(
        received_at=NOW - timedelta(days=40), due_at=NOW - timedelta(days=10)
    )
    fresh = _request(request_type="access")
    closed = _request(
        status="completed",
        received_at=NOW - timedelta(days=40),
        due_at=NOW - timedelta(days=10),
        status_changed_at=NOW - timedelta(days=11),
    )
    session = _SqliteBackedSession([fresh, closed, overdue])

    listing = await list_privacy_requests(session, now=NOW)

    assert listing["total"] == 3
    assert listing["overdue_count"] == 1
    assert listing["internal_target_days"] == 30
    assert {row["status"]: row["count"] for row in listing["by_status"]} == {
        "received": 2,
        "identity_verification": 0,
        "in_progress": 0,
        "completed": 1,
        "rejected": 0,
    }
    # Oldest due first; the two past-due rows precede the fresh one.
    assert listing["items"][-1]["id"] == str(fresh.id)
    due_states = {item["id"]: item["due_state"] for item in listing["items"]}
    assert due_states[str(overdue.id)] == "overdue"
    assert due_states[str(closed.id)] == "closed_on_time"
    assert due_states[str(fresh.id)] == "within_target"

    filtered = await list_privacy_requests(session, status_filter="received", now=NOW)
    assert filtered["total"] == 2
    # Counts still cover every state under the search/type filters.
    assert filtered["overdue_count"] == 1


def test_due_state_boundaries():
    due_soon = _request(due_at=NOW + timedelta(days=7))
    assert privacy_request_due_state(due_soon, now=NOW) == "due_soon"
    at_due = _request(due_at=NOW)
    assert privacy_request_due_state(at_due, now=NOW) == "due_soon"
    closed_late = _request(
        status="rejected", due_at=NOW, status_changed_at=NOW + timedelta(hours=1)
    )
    assert privacy_request_due_state(closed_late, now=NOW) == "closed_late"
    closed_unknown = _request(status="completed", status_changed_at=None)
    assert privacy_request_due_state(closed_unknown, now=NOW) == "unknown"


# --------------------------------------------------------------------------- #
# Workflow
# --------------------------------------------------------------------------- #
async def test_full_workflow_records_verification_and_closing_note():
    row = _request()
    session = _FakeSession([row])

    _, changed, previous = await transition_privacy_request(
        session, row.id, action="start_verification", actor_user_id=ADMIN_ID, now=NOW
    )
    assert (changed, previous, row.status) == (
        True,
        "received",
        "identity_verification",
    )

    _, changed, _ = await transition_privacy_request(
        session,
        row.id,
        action="mark_verified",
        actor_user_id=OTHER_ADMIN_ID,
        now=NOW + timedelta(hours=1),
    )
    assert changed is True
    assert row.status == "in_progress"
    assert row.identity_verified_at == NOW + timedelta(hours=1)
    assert row.identity_verified_by_user_id == OTHER_ADMIN_ID
    # Marking verified auto-assigns the acting administrator.
    assert row.assigned_to_user_id == OTHER_ADMIN_ID

    _, changed, _ = await transition_privacy_request(
        session,
        row.id,
        action="complete",
        actor_user_id=OTHER_ADMIN_ID,
        note="  Account deleted through account controls; confirmation sent. ",
        now=NOW + timedelta(days=1),
    )
    assert changed is True
    assert row.status == "completed"
    assert (
        row.completion_note
        == "Account deleted through account controls; confirmation sent."
    )
    assert session.commits == 3


async def test_identity_verification_cannot_be_skipped():
    row = _request()
    session = _FakeSession([row])
    with pytest.raises(PrivacyRequestTransitionError):
        await transition_privacy_request(
            session, row.id, action="mark_verified", actor_user_id=ADMIN_ID, now=NOW
        )
    with pytest.raises(PrivacyRequestTransitionError):
        await transition_privacy_request(
            session,
            row.id,
            action="complete",
            actor_user_id=ADMIN_ID,
            note="Done.",
            now=NOW,
        )
    assert row.status == "received"
    assert session.commits == 0


async def test_closing_requires_a_note():
    row = _request(status="in_progress", identity_verified_at=NOW)
    session = _FakeSession([row])
    with pytest.raises(PrivacyRequestValidationError, match="note"):
        await transition_privacy_request(
            session, row.id, action="complete", actor_user_id=ADMIN_ID, now=NOW
        )
    with pytest.raises(PrivacyRequestValidationError, match="note"):
        await transition_privacy_request(
            session,
            row.id,
            action="reject",
            actor_user_id=ADMIN_ID,
            note="  ",
            now=NOW,
        )
    assert row.status == "in_progress"
    assert session.commits == 0


async def test_repeat_close_is_idempotent_and_keeps_first_note():
    row = _request(
        status="completed",
        identity_verified_at=NOW,
        completion_note="First note.",
        status_changed_at=NOW,
        status_changed_by_user_id=ADMIN_ID,
    )
    session = _FakeSession([row])
    _, changed, previous = await transition_privacy_request(
        session,
        row.id,
        action="complete",
        actor_user_id=OTHER_ADMIN_ID,
        note="Second note must not replace the first.",
        now=NOW + timedelta(days=1),
    )
    assert changed is False
    assert previous == "completed"
    assert row.completion_note == "First note."
    assert row.status_changed_by_user_id == ADMIN_ID
    assert session.commits == 0


async def test_reopen_returns_to_in_progress_only_when_verified():
    verified = _request(
        status="completed", identity_verified_at=NOW, completion_note="Done."
    )
    session = _FakeSession([verified])
    _, changed, _ = await transition_privacy_request(
        session, verified.id, action="reopen", actor_user_id=ADMIN_ID, now=NOW
    )
    assert changed is True
    assert verified.status == "in_progress"
    assert verified.completion_note is None

    unverified = _request(status="rejected", completion_note="Not our customer.")
    session = _FakeSession([unverified])
    await transition_privacy_request(
        session, unverified.id, action="reopen", actor_user_id=ADMIN_ID, now=NOW
    )
    assert unverified.status == "received"
    assert unverified.completion_note is None

    # Reopening an already-open request is an idempotent no-op.
    _, changed, _ = await transition_privacy_request(
        session, unverified.id, action="reopen", actor_user_id=ADMIN_ID, now=NOW
    )
    assert changed is False


async def test_unknown_request_raises_not_found():
    session = _FakeSession()
    with pytest.raises(PrivacyRequestNotFound):
        await transition_privacy_request(
            session, uuid.uuid4(), action="start_verification", actor_user_id=ADMIN_ID
        )


# --------------------------------------------------------------------------- #
# Assignment
# --------------------------------------------------------------------------- #
async def test_assign_restricted_to_active_platform_administrators():
    row = _request()
    ordinary = _user(uuid.uuid4(), role="user")
    suspended = _user(uuid.uuid4(), status="suspended")
    session = _FakeSession([row, ordinary, suspended])

    for bad_assignee in (ordinary.id, suspended.id, uuid.uuid4()):
        with pytest.raises(PrivacyRequestAssigneeError):
            await assign_privacy_request(
                session, row.id, assignee_user_id=bad_assignee, now=NOW
            )
    assert row.assigned_to_user_id is None

    admin = _user(OTHER_ADMIN_ID)
    session.rows[admin.id] = admin
    _, changed, previous = await assign_privacy_request(
        session, row.id, assignee_user_id=OTHER_ADMIN_ID, now=NOW
    )
    assert changed is True
    assert previous is None
    assert row.assigned_to_user_id == OTHER_ADMIN_ID
    assert row.assigned_at == NOW

    _, changed, _ = await assign_privacy_request(
        session, row.id, assignee_user_id=None, now=NOW
    )
    assert changed is True
    assert row.assigned_to_user_id is None
    assert row.assigned_at is None


async def test_closed_request_cannot_be_assigned():
    row = _request(status="completed")
    session = _FakeSession([row])
    with pytest.raises(PrivacyRequestTransitionError):
        await assign_privacy_request(
            session, row.id, assignee_user_id=ADMIN_ID, now=NOW
        )


# --------------------------------------------------------------------------- #
# Routes: gating + audit hygiene
# --------------------------------------------------------------------------- #
def test_privacy_routes_are_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    expected = {
        ("/api/super-admin/privacy-requests", "GET"),
        ("/api/super-admin/privacy-requests", "POST"),
        ("/api/super-admin/privacy-requests/{request_id}/start-verification", "POST"),
        ("/api/super-admin/privacy-requests/{request_id}/mark-verified", "POST"),
        ("/api/super-admin/privacy-requests/{request_id}/complete", "POST"),
        ("/api/super-admin/privacy-requests/{request_id}/reject", "POST"),
        ("/api/super-admin/privacy-requests/{request_id}/reopen", "POST"),
        ("/api/super-admin/privacy-requests/{request_id}/assign", "POST"),
    }
    found = set()
    for route in router.routes:
        path = getattr(route, "path", "")
        for method in getattr(route, "methods", set()) or set():
            if (path, method) in expected:
                calls = [d.call for d in route.dependant.dependencies]
                assert get_platform_admin in calls, (path, method)
                found.add((path, method))
    assert found == expected


async def test_create_route_audits_without_requester_details():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import (
        PrivacyRequestCreateIn,
        post_privacy_request,
    )
    from app.services import audit as audit_service

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    session = _SqliteBackedSession()
    audit_service._PENDING.clear()

    result = await post_privacy_request(
        payload=PrivacyRequestCreateIn(
            request_type="deletion",
            source="email",
            requester_email="person@example.test",
            summary="Asked to delete their account.",
        ),
        request=SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={}),
        admin=admin,
        db=session,
    )

    assert result["created"] is True
    assert result["request"]["status"] == "received"
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["action"] == "create"
    assert records[0]["resource"] == "privacy_request"
    # No requester identity or summary in the audit record.
    assert "person@example.test" not in str(records[0])
    assert "delete their account" not in str(records[0])


async def test_transition_route_maps_errors_to_http():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import (
        PrivacyRequestNoteIn,
        post_privacy_request_complete,
    )

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={})

    with pytest.raises(HTTPException) as missing:
        await post_privacy_request_complete(
            request_id=uuid.uuid4(),
            payload=PrivacyRequestNoteIn(note="Done."),
            request=request,
            admin=admin,
            db=_FakeSession(),
        )
    assert missing.value.status_code == 404

    row = _request()  # still received: completing must conflict
    with pytest.raises(HTTPException) as conflict:
        await post_privacy_request_complete(
            request_id=row.id,
            payload=PrivacyRequestNoteIn(note="Done."),
            request=request,
            admin=admin,
            db=_FakeSession([row]),
        )
    assert conflict.value.status_code == 409


# --------------------------------------------------------------------------- #
# Migration shape
# --------------------------------------------------------------------------- #
def test_migration_shape_and_rls_classification():
    path = BACKEND / "alembic" / "versions" / "20261231_0099_data_subject_requests.py"
    spec = importlib.util.spec_from_file_location("migration_0099", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0099_data_subject_requests"
    assert module.down_revision == "0098_support_ticket_workflow"
    assert module.GLOBAL_TABLES == ("data_subject_requests",)
    assert module.SERVICE_ONLY_TABLES == ("data_subject_requests",)
    source = path.read_text()
    assert "ENABLE ROW LEVEL SECURITY" in source
    assert "FORCE ROW LEVEL SECURITY" in source
    assert "current_setting('app.bypass_rls', true) = 'on'" in source
    assert "GRANT SELECT, INSERT, UPDATE, DELETE" in source


def test_dict_shape():
    row = _request()
    result = privacy_request_dict(row, now=NOW)
    assert result["id"] == str(row.id)
    assert result["due_state"] == "within_target"
    assert result["identity_verified_at"] is None
    assert result["completion_note"] is None
