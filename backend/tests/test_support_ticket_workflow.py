"""Support-ticket status/assignment workflow (Super Admin section 4).

Covers the new → in_progress → resolved state machine (invalid moves
refused, repeats idempotent with the original actor/timestamp kept,
reopen clears the resolution note), assignment restricted to active
platform administrators (fail-closed), the platform-admin gating and
audit logging of the endpoints, and the migration shape. Database
behaviour uses the in-memory fake-session pattern of the other platform
suites; row-level security posture is unchanged by the column-only
migration (``contact_submissions`` stays service-only) and is pinned as
data.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.database.models.contact import ContactSubmission, SupportTicketStatus
from app.database.models.user import UserRole, UserStatus
from app.services.platform_admin.support import (
    SupportTicketAssigneeError,
    SupportTicketNotFound,
    SupportTicketTransitionError,
    assign_support_ticket,
    support_ticket_dict,
    transition_support_ticket,
)

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 29, 18, 10, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()
OTHER_ADMIN_ID = uuid.uuid4()


def _ticket(status: str = SupportTicketStatus.NEW, **overrides) -> ContactSubmission:
    fields = {
        "id": uuid.uuid4(),
        "name": "Example Visitor",
        "email": "visitor@example.test",
        "company": "Example Co",
        "message": "Please show me a demo.",
        "type": "demo",
        "ticket_status": status,
        "created_at": NOW - timedelta(hours=2),
    }
    fields.update(overrides)
    return ContactSubmission(**fields)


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

    def __init__(self, tickets=(), users=()):
        self.rows = {row.id: row for row in (*tickets, *users)}
        self.info: dict = {}
        self.commits = 0
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        for row_id, row in self.rows.items():
            if row_id in values:
                return row
        return None

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        return None

    async def refresh(self, _row):
        return None


# --------------------------------------------------------------------------- #
# State machine
# --------------------------------------------------------------------------- #
async def test_start_auto_assigns_then_resolve_records_actor_time_and_note():
    ticket = _ticket()
    session = _FakeSession([ticket])

    started, changed, previous = await transition_support_ticket(
        session, ticket.id, action="start", actor_user_id=ADMIN_ID, now=NOW
    )
    assert changed is True
    assert previous == "new"
    assert started.ticket_status == "in_progress"
    assert started.assigned_to_user_id == ADMIN_ID
    assert started.assigned_at == NOW
    assert started.status_changed_at == NOW
    assert started.status_changed_by_user_id == ADMIN_ID

    resolved, changed, previous = await transition_support_ticket(
        session,
        ticket.id,
        action="resolve",
        actor_user_id=OTHER_ADMIN_ID,
        note="  Replied from the team mailbox.  ",
        now=NOW + timedelta(minutes=30),
    )
    assert changed is True
    assert previous == "in_progress"
    assert resolved.ticket_status == "resolved"
    assert resolved.resolution_note == "Replied from the team mailbox."
    assert resolved.status_changed_by_user_id == OTHER_ADMIN_ID
    # Resolving never rewrites the assignment.
    assert resolved.assigned_to_user_id == ADMIN_ID
    assert session.commits == 2


async def test_start_keeps_an_existing_assignee():
    ticket = _ticket(assigned_to_user_id=OTHER_ADMIN_ID, assigned_at=NOW)
    session = _FakeSession([ticket])
    started, changed, _ = await transition_support_ticket(
        session, ticket.id, action="start", actor_user_id=ADMIN_ID, now=NOW
    )
    assert changed is True
    assert started.assigned_to_user_id == OTHER_ADMIN_ID
    assert started.assigned_at == NOW


async def test_repeating_current_state_is_idempotent_and_keeps_history():
    ticket = _ticket()
    session = _FakeSession([ticket])
    await transition_support_ticket(
        session, ticket.id, action="start", actor_user_id=ADMIN_ID, now=NOW
    )
    again, changed, previous = await transition_support_ticket(
        session,
        ticket.id,
        action="start",
        actor_user_id=OTHER_ADMIN_ID,
        now=NOW + timedelta(hours=2),
    )
    assert changed is False
    assert previous == "in_progress"
    assert again.status_changed_at == NOW
    assert again.status_changed_by_user_id == ADMIN_ID

    await transition_support_ticket(
        session,
        ticket.id,
        action="resolve",
        actor_user_id=ADMIN_ID,
        note="Checked.",
        now=NOW,
    )
    again, changed, _ = await transition_support_ticket(
        session,
        ticket.id,
        action="resolve",
        actor_user_id=OTHER_ADMIN_ID,
        note="Different note must not overwrite.",
        now=NOW + timedelta(hours=3),
    )
    assert changed is False
    assert again.resolution_note == "Checked."
    assert again.status_changed_by_user_id == ADMIN_ID
    assert session.commits == 2  # idempotent repeats write nothing


async def test_reopen_returns_to_in_progress_and_clears_note():
    ticket = _ticket(
        SupportTicketStatus.RESOLVED,
        assigned_to_user_id=ADMIN_ID,
        resolution_note="Replied.",
    )
    session = _FakeSession([ticket])
    reopened, changed, previous = await transition_support_ticket(
        session, ticket.id, action="reopen", actor_user_id=OTHER_ADMIN_ID, now=NOW
    )
    assert changed is True
    assert previous == "resolved"
    assert reopened.ticket_status == "in_progress"
    assert reopened.resolution_note is None
    assert reopened.assigned_to_user_id == ADMIN_ID
    assert reopened.status_changed_by_user_id == OTHER_ADMIN_ID


@pytest.mark.parametrize(
    ("status", "action"),
    [
        (SupportTicketStatus.NEW, "resolve"),
        (SupportTicketStatus.NEW, "reopen"),
        (SupportTicketStatus.RESOLVED, "start"),
    ],
)
async def test_invalid_transitions_are_refused(status, action):
    ticket = _ticket(status)
    session = _FakeSession([ticket])
    with pytest.raises(SupportTicketTransitionError) as exc:
        await transition_support_ticket(
            session, ticket.id, action=action, actor_user_id=ADMIN_ID, now=NOW
        )
    assert exc.value.current_status == status
    assert ticket.ticket_status == status
    assert session.commits == 0


async def test_unknown_ticket_is_not_found():
    session = _FakeSession()
    with pytest.raises(SupportTicketNotFound):
        await transition_support_ticket(
            session, uuid.uuid4(), action="start", actor_user_id=ADMIN_ID, now=NOW
        )
    with pytest.raises(SupportTicketNotFound):
        await assign_support_ticket(session, uuid.uuid4(), assignee_user_id=None)


# --------------------------------------------------------------------------- #
# Assignment
# --------------------------------------------------------------------------- #
async def test_assign_and_unassign_platform_admin():
    ticket = _ticket()
    session = _FakeSession([ticket], users=[_user(OTHER_ADMIN_ID)])
    assigned, changed, previous = await assign_support_ticket(
        session, ticket.id, assignee_user_id=OTHER_ADMIN_ID, now=NOW
    )
    assert changed is True
    assert previous is None
    assert assigned.assigned_to_user_id == OTHER_ADMIN_ID
    assert assigned.assigned_at == NOW
    # Assignment alone never moves the status.
    assert assigned.ticket_status == "new"

    again, changed, previous = await assign_support_ticket(
        session, ticket.id, assignee_user_id=OTHER_ADMIN_ID, now=NOW
    )
    assert changed is False
    assert previous == str(OTHER_ADMIN_ID)

    unassigned, changed, _ = await assign_support_ticket(
        session, ticket.id, assignee_user_id=None, now=NOW
    )
    assert changed is True
    assert unassigned.assigned_to_user_id is None
    assert unassigned.assigned_at is None
    assert session.commits == 2


@pytest.mark.parametrize(
    "assignee",
    [
        None,  # unknown account
        _user(OTHER_ADMIN_ID, role="user"),
        _user(OTHER_ADMIN_ID, role="manager"),
        _user(OTHER_ADMIN_ID, status="suspended"),
        _user(OTHER_ADMIN_ID, deleted_at=NOW),
    ],
)
async def test_assign_refuses_non_platform_admins_fail_closed(assignee):
    ticket = _ticket()
    users = [assignee] if assignee is not None else []
    session = _FakeSession([ticket], users=users)
    with pytest.raises(SupportTicketAssigneeError):
        await assign_support_ticket(
            session, ticket.id, assignee_user_id=OTHER_ADMIN_ID, now=NOW
        )
    assert ticket.assigned_to_user_id is None
    assert session.commits == 0


async def test_assign_resolved_ticket_conflicts_until_reopened():
    ticket = _ticket(SupportTicketStatus.RESOLVED)
    session = _FakeSession([ticket], users=[_user(OTHER_ADMIN_ID)])
    with pytest.raises(SupportTicketTransitionError) as exc:
        await assign_support_ticket(
            session, ticket.id, assignee_user_id=OTHER_ADMIN_ID, now=NOW
        )
    assert exc.value.current_status == "resolved"
    assert session.commits == 0


def test_ticket_dict_carries_workflow_state():
    ticket = _ticket(
        SupportTicketStatus.IN_PROGRESS,
        assigned_to_user_id=ADMIN_ID,
        assigned_at=NOW,
        status_changed_at=NOW,
        status_changed_by_user_id=ADMIN_ID,
    )
    payload = support_ticket_dict(ticket)
    assert payload["ticket_status"] == "in_progress"
    assert payload["assigned_to_user_id"] == str(ADMIN_ID)
    assert payload["assigned_at"] == NOW.isoformat()
    assert payload["status_changed_by_user_id"] == str(ADMIN_ID)
    assert payload["resolution_note"] is None


# --------------------------------------------------------------------------- #
# Routes: gating, status codes, audit
# --------------------------------------------------------------------------- #
def test_ticket_routes_are_platform_admin_gated():
    from app.api.super_admin.customers import router
    from app.api.super_admin.deps import get_platform_admin

    def deps(path, method):
        matches = [
            r
            for r in router.routes
            if getattr(r, "path", "") == path and method in r.methods
        ]
        assert len(matches) == 1, (path, method)
        return [d.call for d in matches[0].dependant.dependencies]

    base = "/api/super-admin/contact-submissions/{ticket_id}"
    for action in ("start", "resolve", "reopen", "assign"):
        assert get_platform_admin in deps(f"{base}/{action}", "POST")
    assert get_platform_admin in deps("/api/super-admin/contact-submissions", "GET")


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


async def test_start_route_audits_the_write_without_content():
    from app.api.super_admin.customers import post_support_ticket_start
    from app.services import audit as audit_service

    ticket = _ticket()
    session = _FakeSession([ticket])
    audit_service._PENDING.clear()

    result = await post_support_ticket_start(
        ticket.id, _request(), admin=_admin_context(), db=session
    )
    assert result["changed"] is True
    assert result["ticket"]["ticket_status"] == "in_progress"
    assert result["ticket"]["assigned_to_user_id"] == str(ADMIN_ID)

    records = list(audit_service._PENDING)
    assert len(records) == 1
    record = records[0]
    assert record["action"] == "update"
    assert record["resource"] == "support_ticket"
    assert record["resource_id"] == str(ticket.id)
    assert record["user_id"] == str(ADMIN_ID)
    assert record["before"] == {"ticket_status": "new"}
    assert record["after"] == {
        "ticket_status": "in_progress",
        "assigned_to_user_id": str(ADMIN_ID),
    }
    assert record["meta"]["ticket_action"] == "start"
    # Submission content never enters the audit record.
    assert "demo" not in str(record).lower().replace("example", "")


async def test_route_status_codes_for_conflict_not_found_and_bad_assignee():
    from app.api.super_admin.customers import (
        SupportTicketAssignIn,
        SupportTicketResolveIn,
        post_support_ticket_assign,
        post_support_ticket_resolve,
    )

    new_ticket = _ticket()
    with pytest.raises(HTTPException) as exc:
        await post_support_ticket_resolve(
            new_ticket.id,
            SupportTicketResolveIn(note=None),
            _request(),
            admin=_admin_context(),
            db=_FakeSession([new_ticket]),
        )
    assert exc.value.status_code == 409
    assert "new" in exc.value.detail

    with pytest.raises(HTTPException) as exc:
        await post_support_ticket_resolve(
            uuid.uuid4(),
            SupportTicketResolveIn(note=None),
            _request(),
            admin=_admin_context(),
            db=_FakeSession(),
        )
    assert exc.value.status_code == 404

    ticket = _ticket()
    with pytest.raises(HTTPException) as exc:
        await post_support_ticket_assign(
            ticket.id,
            SupportTicketAssignIn(assignee_user_id=OTHER_ADMIN_ID),
            _request(),
            admin=_admin_context(),
            db=_FakeSession([ticket], users=[_user(OTHER_ADMIN_ID, role="user")]),
        )
    assert exc.value.status_code == 422
    assert ticket.assigned_to_user_id is None


def test_resolve_note_is_length_bounded():
    from pydantic import ValidationError

    from app.api.super_admin.customers import SupportTicketResolveIn

    with pytest.raises(ValidationError):
        SupportTicketResolveIn(note="x" * 1001)


# --------------------------------------------------------------------------- #
# Migration shape
# --------------------------------------------------------------------------- #
def test_migration_0098_shape():
    path = BACKEND / "alembic" / "versions" / "20261229_0098_support_ticket_workflow.py"
    spec = importlib.util.spec_from_file_location("migration_0098", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0098_support_ticket_workflow"
    assert module.down_revision == "0097_request_bucket_latency"
    source = path.read_text(encoding="utf-8")
    for column in (
        "ticket_status",
        "assigned_to_user_id",
        "assigned_at",
        "status_changed_at",
        "status_changed_by_user_id",
        "resolution_note",
    ):
        assert f'"{column}"' in source
    # Column-only migration: RLS posture is documented, never altered.
    assert "service-only" in source
    assert "CREATE POLICY" not in source
    assert "ALTER TABLE" not in source.upper().replace("ALTERED", "")
