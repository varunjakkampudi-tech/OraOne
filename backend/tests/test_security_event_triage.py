"""Security-event acknowledge/resolve workflow (Super Admin section 8).

Covers the open → acknowledged → resolved state machine (invalid moves
refused, repeats idempotent with the original actor/timestamp kept),
the platform-admin gating and audit logging of the endpoints, and the
migration shape. Database behaviour uses the in-memory fake-session
pattern of the other platform suites; row-level security posture is
unchanged by the column-only migration and is pinned as data.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.database.models.operations import SecurityEvent, SecurityEventStatus
from app.services.platform_admin.operations import (
    SecurityEventNotFound,
    SecurityEventTransitionError,
    acknowledge_security_event,
    resolve_security_event,
    security,
    security_event_dict,
)

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 28, 22, 30, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()
OTHER_ADMIN_ID = uuid.uuid4()


def _event(status: str = SecurityEventStatus.OPEN) -> SecurityEvent:
    return SecurityEvent(
        id=uuid.uuid4(),
        severity="high",
        event_type="suspicious_activity",
        title="Repeated failed sign-ins",
        status=status,
        created_at=NOW - timedelta(hours=1),
    )


class _FakeSession:
    """In-memory session resolving the locked event select by bound id."""

    def __init__(self, events=()):
        self.events = {event.id: event for event in events}
        self.info: dict = {}
        self.commits = 0
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        for event_id, event in self.events.items():
            if event_id in values:
                return event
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
async def test_acknowledge_then_resolve_records_actor_time_and_note():
    event = _event()
    session = _FakeSession([event])

    acknowledged, changed, previous = await acknowledge_security_event(
        session, event.id, actor_user_id=ADMIN_ID, now=NOW
    )
    assert changed is True
    assert previous == "open"
    assert acknowledged.status == "acknowledged"
    assert acknowledged.acknowledged_at == NOW
    assert acknowledged.acknowledged_by_user_id == ADMIN_ID
    assert acknowledged.resolved_at is None

    resolved, changed, previous = await resolve_security_event(
        session,
        event.id,
        actor_user_id=OTHER_ADMIN_ID,
        note="  Source blocked at the edge.  ",
        now=NOW + timedelta(minutes=30),
    )
    assert changed is True
    assert previous == "acknowledged"
    assert resolved.status == "resolved"
    assert resolved.resolved_at == NOW + timedelta(minutes=30)
    assert resolved.resolved_by_user_id == OTHER_ADMIN_ID
    assert resolved.resolution_note == "Source blocked at the edge."
    assert session.commits == 2


async def test_repeating_current_state_is_idempotent_and_keeps_history():
    event = _event()
    session = _FakeSession([event])
    await acknowledge_security_event(session, event.id, actor_user_id=ADMIN_ID, now=NOW)

    again, changed, previous = await acknowledge_security_event(
        session,
        event.id,
        actor_user_id=OTHER_ADMIN_ID,
        now=NOW + timedelta(hours=2),
    )
    assert changed is False
    assert previous == "acknowledged"
    assert again.acknowledged_at == NOW
    assert again.acknowledged_by_user_id == ADMIN_ID

    await resolve_security_event(
        session, event.id, actor_user_id=ADMIN_ID, note="Checked.", now=NOW
    )
    again, changed, _ = await resolve_security_event(
        session,
        event.id,
        actor_user_id=OTHER_ADMIN_ID,
        note="Different note must not overwrite.",
        now=NOW + timedelta(hours=3),
    )
    assert changed is False
    assert again.resolved_at == NOW
    assert again.resolved_by_user_id == ADMIN_ID
    assert again.resolution_note == "Checked."
    assert session.commits == 2  # idempotent repeats write nothing


async def test_invalid_transitions_are_refused():
    open_event = _event()
    session = _FakeSession([open_event])
    with pytest.raises(SecurityEventTransitionError) as exc:
        await resolve_security_event(
            session, open_event.id, actor_user_id=ADMIN_ID, now=NOW
        )
    assert exc.value.current_status == "open"
    assert open_event.status == "open"
    assert open_event.resolved_at is None

    resolved_event = _event(SecurityEventStatus.RESOLVED)
    session = _FakeSession([resolved_event])
    with pytest.raises(SecurityEventTransitionError) as exc:
        await acknowledge_security_event(
            session, resolved_event.id, actor_user_id=ADMIN_ID, now=NOW
        )
    assert exc.value.current_status == "resolved"
    assert resolved_event.status == "resolved"
    assert session.commits == 0


async def test_unknown_event_is_not_found():
    session = _FakeSession()
    with pytest.raises(SecurityEventNotFound):
        await acknowledge_security_event(
            session, uuid.uuid4(), actor_user_id=ADMIN_ID, now=NOW
        )


def test_event_dict_carries_triage_state():
    event = _event(SecurityEventStatus.ACKNOWLEDGED)
    event.acknowledged_at = NOW
    event.acknowledged_by_user_id = ADMIN_ID
    payload = security_event_dict(event)
    assert payload["status"] == "acknowledged"
    assert payload["acknowledged_at"] == NOW.isoformat()
    assert payload["acknowledged_by_user_id"] == str(ADMIN_ID)
    assert payload["resolved_at"] is None
    assert payload["resolution_note"] is None


async def test_security_summary_reports_all_statuses_and_filters_recent():
    captured = {}

    class _AggregateSession:
        async def execute(self, stmt):
            text = str(stmt)
            if "GROUP BY security_events.severity" in text:
                rows = [("high", 2), ("low", 1)]
            elif "GROUP BY security_events.event_type" in text:
                rows = [("suspicious_activity", 3)]
            elif "GROUP BY security_events.status" in text:
                rows = [("open", 2), ("resolved", 1)]
            else:
                captured["recent_sql"] = text
                captured["recent_params"] = list(stmt.compile().params.values())
                rows = []
            return SimpleNamespace(all=lambda: rows)

    summary = await security(_AggregateSession(), status_filter="open")
    assert summary["by_status"] == [
        {"status": "open", "count": 2},
        {"status": "acknowledged", "count": 0},
        {"status": "resolved", "count": 1},
    ]
    assert summary["status_filter"] == "open"
    assert "security_events.status" in captured["recent_sql"]
    assert "open" in captured["recent_params"]


# --------------------------------------------------------------------------- #
# Routes: gating, status codes, audit
# --------------------------------------------------------------------------- #
def test_triage_routes_are_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    def deps(path, method):
        matches = [
            r
            for r in router.routes
            if getattr(r, "path", "") == path and method in r.methods
        ]
        assert len(matches) == 1, (path, method)
        return [d.call for d in matches[0].dependant.dependencies]

    base = "/api/super-admin/security/events/{event_id}"
    assert get_platform_admin in deps(f"{base}/acknowledge", "POST")
    assert get_platform_admin in deps(f"{base}/resolve", "POST")
    assert get_platform_admin in deps("/api/super-admin/security", "GET")


def _admin_context():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.database.models.user import UserRole

    return PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )


def _request():
    return SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={},
    )


async def test_acknowledge_route_audits_the_write():
    from app.api.super_admin.operations import post_security_event_acknowledge
    from app.services import audit as audit_service

    event = _event()
    session = _FakeSession([event])
    audit_service._PENDING.clear()

    result = await post_security_event_acknowledge(
        event.id, _request(), admin=_admin_context(), db=session
    )
    assert result["changed"] is True
    assert result["event"]["status"] == "acknowledged"

    records = list(audit_service._PENDING)
    assert len(records) == 1
    record = records[0]
    assert record["action"] == "update"
    assert record["resource"] == "security_event"
    assert record["resource_id"] == str(event.id)
    assert record["user_id"] == str(ADMIN_ID)
    assert record["before"] == {"status": "open"}
    assert record["after"] == {"status": "acknowledged"}
    assert record["meta"]["triage_action"] == "acknowledge"
    assert record["meta"]["changed"] is True


async def test_resolve_route_conflict_and_not_found_status_codes():
    from app.api.super_admin.operations import (
        SecurityEventResolveIn,
        post_security_event_resolve,
    )

    open_event = _event()
    with pytest.raises(HTTPException) as exc:
        await post_security_event_resolve(
            open_event.id,
            SecurityEventResolveIn(note=None),
            _request(),
            admin=_admin_context(),
            db=_FakeSession([open_event]),
        )
    assert exc.value.status_code == 409
    assert "open" in exc.value.detail

    with pytest.raises(HTTPException) as exc:
        await post_security_event_resolve(
            uuid.uuid4(),
            SecurityEventResolveIn(note=None),
            _request(),
            admin=_admin_context(),
            db=_FakeSession(),
        )
    assert exc.value.status_code == 404


def test_resolve_note_is_length_bounded():
    from pydantic import ValidationError

    from app.api.super_admin.operations import SecurityEventResolveIn

    with pytest.raises(ValidationError):
        SecurityEventResolveIn(note="x" * 1001)


# --------------------------------------------------------------------------- #
# Migration shape
# --------------------------------------------------------------------------- #
def test_migration_0093_shape():
    path = BACKEND / "alembic" / "versions" / "20261228_0093_security_event_triage.py"
    spec = importlib.util.spec_from_file_location("migration_0093", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0093_security_event_triage"
    # Authored in parallel with 0091/0092: repoint to the 0092 revision
    # id at integration (see the migration docstring).
    assert module.down_revision == "0092_worker_heartbeats"
    source = path.read_text(encoding="utf-8")
    for column in (
        "status",
        "acknowledged_at",
        "acknowledged_by_user_id",
        "resolved_at",
        "resolved_by_user_id",
        "resolution_note",
    ):
        assert f'"{column}"' in source
    assert "ck_security_events_status" in source
    assert "ix_security_events_status" in source
    # Column-only change: no policy/grant/table statements, so the
    # existing security_events RLS posture cannot widen here.
    assert "CREATE POLICY" not in source
    assert "GRANT" not in source
    assert "create_table" not in source
