"""Booking requests: visitor capture, dedupe, and team confirmation.

No PostgreSQL here: a fake session enforces the same partial unique
indexes migration 0085 creates (one live request per dedupe key, one row
per visitor-session idempotency key) and raises ``IntegrityError`` on
flush exactly where PostgreSQL would, including a hidden "concurrent
winner" that look-ups miss until the loser's flush fails. The indexes
and the RLS policy themselves are only provable against PostgreSQL
(CI / deployed database); the migration contract is pinned as data.

The honesty rule under test throughout: capture stores ``requested`` and
says so. Only a team status change can produce ``confirmed``.
"""

from __future__ import annotations

import importlib.util
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks, HTTPException, Response
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.api.booking_requests import routes as booking_routes
from app.api.widgets import public_actions
from app.core.permissions import Permission
from app.database.models.booking_request import (
    BookingRequest,
    BookingRequestStatus,
)
from app.database.models.lead import Lead
from app.database.models.widget_event import WidgetEvent, WidgetEventType
from app.middleware.project_context import ProjectContext
from app.schemas.booking_requests import (
    BookingRequestUpdate,
    WidgetBookingCancelRequest,
    WidgetBookingRequest,
)
from app.services import audit as audit_service
from app.services import booking_request_service as service
from app.services import email_service, notifications

BACKEND = Path(__file__).resolve().parents[1]
MIGRATION = BACKEND / "alembic" / "versions" / "20261223_0085_booking_requests.py"

ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
OTHER_ORG = uuid.UUID("99999999-9999-9999-9999-999999999999")
PROJECT = uuid.UUID("22222222-2222-2222-2222-222222222222")
OTHER_PROJECT = uuid.UUID("33333333-3333-3333-3333-333333333333")
USER = uuid.UUID("44444444-4444-4444-4444-444444444444")
WIDGET = uuid.UUID("55555555-5555-5555-5555-555555555555")
SESSION = uuid.UUID("66666666-6666-6666-6666-666666666666")
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
PREFERRED = NOW + timedelta(days=1)

PCTX = ProjectContext(
    user_id=USER,
    organization_id=ORG,
    membership_role="owner",
    project_id=PROJECT,
    project_slug="main",
    is_default_project=True,
)


class FakeSession:
    """In-memory session enforcing the migration-0085 unique indexes."""

    def __init__(self):
        self.rows: list[BookingRequest] = []
        self.events: list[WidgetEvent] = []
        self.pending: list = []
        self.hidden_ids: set = set()
        self.lead_id_value = None
        self._seq = 0
        self._snapshot: list = []

    # -- seeding / snapshots -------------------------------------------
    def seed(self, row: BookingRequest) -> BookingRequest:
        self._stamp(row)
        self.rows.append(row)
        self._take_snapshot()
        return row

    def _stamp(self, obj) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        self._seq += 1
        moment = NOW + timedelta(seconds=self._seq)
        if getattr(obj, "created_at", None) is None:
            obj.created_at = moment
        if getattr(obj, "updated_at", None) is None:
            obj.updated_at = moment

    def _take_snapshot(self) -> None:
        self._snapshot = [(row, dict(row.__dict__)) for row in self.rows]

    def _restore_snapshot(self) -> None:
        for row, state in self._snapshot:
            row.__dict__.clear()
            row.__dict__.update(state)
        self.pending = []

    # -- session surface -------------------------------------------------
    def add(self, obj) -> None:
        self._stamp(obj)
        self.pending.append(obj)

    def _validate(self, rows: list[BookingRequest]) -> None:
        live_keys = [
            r.dedupe_key for r in rows if r.status in ("requested", "confirmed")
        ]
        if len(live_keys) != len(set(live_keys)):
            raise IntegrityError(
                "insert", {}, Exception("uq_booking_requests_live_dedupe")
            )
        idem = [
            (r.widget_session_id, r.idempotency_key)
            for r in rows
            if r.widget_session_id is not None and r.idempotency_key is not None
        ]
        if len(idem) != len(set(idem)):
            raise IntegrityError(
                "insert", {}, Exception("uq_booking_requests_session_idempotency")
            )

    async def flush(self) -> None:
        bookings = [o for o in self.pending if isinstance(o, BookingRequest)]
        try:
            self._validate(self.rows + bookings)
        except IntegrityError:
            # The concurrent winner becomes visible to the re-read.
            self.hidden_ids.clear()
            raise
        self.rows.extend(bookings)
        self.events.extend(o for o in self.pending if isinstance(o, WidgetEvent))
        self.pending = []
        self._take_snapshot()

    async def commit(self) -> None:
        try:
            self._validate(
                self.rows + [o for o in self.pending if isinstance(o, BookingRequest)]
            )
        except IntegrityError:
            self.hidden_ids.clear()
            raise
        await self.flush()

    async def rollback(self) -> None:
        self._restore_snapshot()

    async def refresh(self, obj) -> None:
        return None

    async def get(self, model, key):
        return None

    def begin_nested(self):
        session = self

        @asynccontextmanager
        async def _savepoint():
            pending_before = list(session.pending)
            try:
                yield session
            except Exception:
                session.pending = pending_before
                raise

        return _savepoint()

    # -- queries ---------------------------------------------------------
    def _visible(self) -> list[BookingRequest]:
        rows = [r for r in self.rows if r.id not in self.hidden_ids]
        return sorted(rows, key=lambda r: r.created_at, reverse=True)

    async def scalar(self, stmt):
        entity = stmt.column_descriptions[0].get("entity")
        if entity is Lead:
            return self.lead_id_value
        if entity is not BookingRequest:
            return None
        sql = str(stmt)
        values = list(stmt.compile().params.values())
        for row in self._visible():
            if row.organization_id not in values or row.project_id not in values:
                continue
            if "idempotency_key =" in sql:
                if row.idempotency_key in values and row.widget_session_id in values:
                    return row
            elif "widget_session_id =" in sql:
                # Visitor cancel: scoped to the exact visitor session.
                if row.id in values and row.widget_session_id in values:
                    return row
            elif "dedupe_key =" in sql:
                if row.dedupe_key in values and row.status in (
                    "requested",
                    "confirmed",
                ):
                    return row
            elif row.id in values:
                return row
        return None

    async def scalars(self, stmt):
        sql = str(stmt)
        params = stmt.compile().params
        values = list(params.values())
        rows = [
            r
            for r in self._visible()
            if r.organization_id in values and r.project_id in values
        ]
        if "status =" in sql:
            wanted = [v for v in values if v in BookingRequestStatus.ALL]
            rows = [r for r in rows if r.status in wanted]
        if "lead_id =" in sql:
            rows = [r for r in rows if r.lead_id in values]
        limit = params.get("param_1") or params.get("limit_1")
        offset = params.get("param_2") or params.get("offset_1") or 0
        if isinstance(limit, int):
            rows = rows[offset : offset + limit]
        return SimpleNamespace(all=lambda: rows)


def make_row(**overrides) -> BookingRequest:
    values = dict(
        organization_id=ORG,
        project_id=PROJECT,
        widget_id=WIDGET,
        widget_session_id=SESSION,
        service_name="Haircut",
        preferred_at=PREFERRED,
        contact_email="visitor@example.com",
        status=BookingRequestStatus.requested,
        source="widget",
        dedupe_key=service.dedupe_key_for(
            organization_id=ORG,
            project_id=PROJECT,
            service_name="Haircut",
            preferred_at=PREFERRED,
            preferred_text=None,
            contact_email="visitor@example.com",
            contact_phone=None,
        ),
    )
    values.update(overrides)
    return BookingRequest(**values)


async def create(session: FakeSession, **overrides):
    values = dict(
        organization_id=ORG,
        project_id=PROJECT,
        service_name="Haircut",
        preferred_at=PREFERRED,
        contact_name="Test Visitor",
        contact_email="Visitor@Example.com",
        widget_id=WIDGET,
        widget_session_id=SESSION,
        now=NOW,
    )
    values.update(overrides)
    return await service.create_booking_request(session, **values)


# ─────────────────────────── schema validation ───────────────────────────


def _payload(**overrides) -> dict:
    values = dict(
        public_key="pk_test",
        visitor_id="v_1",
        service="Haircut",
        preferred_text="tomorrow evening",
        phone="+91 98765 43210",
    )
    values.update(overrides)
    return values


def test_schema_requires_service_preferred_and_contact():
    assert WidgetBookingRequest(**_payload()).service == "Haircut"
    with pytest.raises(ValidationError):
        WidgetBookingRequest(**_payload(service="   "))
    with pytest.raises(ValidationError):
        WidgetBookingRequest(**_payload(preferred_text=None))
    with pytest.raises(ValidationError):
        WidgetBookingRequest(**_payload(phone=None))
    with pytest.raises(ValidationError):
        WidgetBookingRequest(**_payload(idempotency_key="bad key!"))


def test_schema_rejects_naive_preferred_at():
    with pytest.raises(ValidationError):
        WidgetBookingRequest(
            **_payload(preferred_text=None, preferred_at="2026-12-24T10:00:00")
        )
    ok = WidgetBookingRequest(
        **_payload(preferred_text=None, preferred_at="2026-12-24T10:00:00+05:30")
    )
    assert ok.preferred_at is not None and ok.preferred_at.tzinfo is not None


# ─────────────────────────── capture + dedupe ───────────────────────────


async def test_create_stores_requested_never_confirmed():
    session = FakeSession()
    row, created = await create(session)
    assert created is True
    assert row.status == "requested"
    assert row.scheduled_at is None
    assert row.contact_email == "visitor@example.com"
    assert "not confirmed" in service.status_detail(row.status)


async def test_repeat_submission_dedupes_to_same_row():
    session = FakeSession()
    first, _ = await create(session)
    await session.commit()
    again, created = await create(session, service_name="  haircut ")
    assert created is False
    assert again.id == first.id
    assert len(session.rows) == 1


async def test_different_service_or_project_is_a_new_request():
    session = FakeSession()
    await create(session)
    await session.commit()
    other_service, created = await create(session, service_name="Shave")
    assert created is True
    other_project, created = await create(session, project_id=OTHER_PROJECT)
    assert created is True
    assert other_service.id != other_project.id
    assert len(session.rows) == 3


async def test_declined_request_does_not_block_a_fresh_one():
    session = FakeSession()
    first, _ = await create(session)
    await session.commit()
    service.apply_status_change(
        first, new_status="declined", actor_user_id=USER, now=NOW
    )
    await session.commit()
    fresh, created = await create(session)
    assert created is True
    assert fresh.id != first.id
    assert fresh.status == "requested"


async def test_idempotency_key_retry_and_conflict():
    session = FakeSession()
    first, _ = await create(session, idempotency_key="attempt-1")
    await session.commit()
    retry, created = await create(session, idempotency_key="attempt-1")
    assert (created, retry.id) == (False, first.id)
    with pytest.raises(service.BookingRequestConflict):
        await create(session, service_name="Shave", idempotency_key="attempt-1")


async def test_idempotent_retry_after_decline_returns_declined_truthfully():
    session = FakeSession()
    first, _ = await create(session, idempotency_key="attempt-2")
    await session.commit()
    service.apply_status_change(first, new_status="declined", now=NOW)
    await session.commit()
    retry, created = await create(session, idempotency_key="attempt-2")
    assert created is False
    assert retry.status == "declined"
    assert "could not take" in service.status_detail(retry.status)


async def test_concurrent_winner_is_returned_not_duplicated():
    session = FakeSession()
    winner = session.seed(make_row())
    session.hidden_ids.add(winner.id)
    row, created = await create(session)
    assert created is False
    assert row.id == winner.id
    assert len(session.rows) == 1


async def test_create_validation_refuses_unusable_input():
    session = FakeSession()
    with pytest.raises(service.BookingRequestError):
        await create(session, preferred_at=NOW - timedelta(days=1))
    with pytest.raises(service.BookingRequestError):
        await create(session, contact_email="not-an-email")
    with pytest.raises(service.BookingRequestError):
        await create(session, contact_email=None, contact_phone="123")
    with pytest.raises(service.BookingRequestError):
        await create(session, contact_email=None, contact_phone=None)
    with pytest.raises(service.BookingRequestError):
        await create(session, preferred_at=None, preferred_text=None)
    assert session.rows == []


async def test_preferred_text_only_and_phone_contact():
    session = FakeSession()
    row, created = await create(
        session,
        preferred_at=None,
        preferred_text="Tomorrow evening",
        contact_email=None,
        contact_phone="+91 98765 43210",
    )
    assert created is True
    assert row.preferred_text == "Tomorrow evening"
    assert row.contact_phone == "+919876543210"


# ─────────────────────────── lifecycle ───────────────────────────


def test_confirm_sets_scheduled_from_preferred_and_actor():
    row = make_row()
    service.apply_status_change(
        row, new_status="confirmed", actor_user_id=USER, now=NOW
    )
    assert row.status == "confirmed"
    assert row.scheduled_at == PREFERRED
    assert row.status_changed_by == USER
    assert row.status_changed_at == NOW


def test_confirm_with_team_chosen_time():
    row = make_row(preferred_at=None, preferred_text="tomorrow evening")
    chosen = PREFERRED + timedelta(hours=2)
    service.apply_status_change(
        row,
        new_status="confirmed",
        scheduled_at=chosen,
        scheduled_at_set=True,
        now=NOW,
    )
    assert row.scheduled_at == chosen


def test_illegal_transitions_conflict_and_same_status_is_noop():
    row = make_row(status="declined")
    with pytest.raises(service.BookingRequestConflict):
        service.apply_status_change(row, new_status="confirmed")
    service.apply_status_change(row, new_status="requested", now=NOW)
    assert row.scheduled_at is None
    service.apply_status_change(row, new_status="confirmed", now=NOW)
    with pytest.raises(service.BookingRequestConflict):
        service.apply_status_change(row, new_status="declined")
    service.apply_status_change(row, new_status="confirmed", now=NOW)  # retry
    service.apply_status_change(row, new_status="cancelled", now=NOW)
    assert row.status == "cancelled"
    with pytest.raises(service.BookingRequestError):
        service.apply_status_change(row, new_status="maybe")


def test_owner_note_set_and_clear():
    row = make_row()
    service.apply_status_change(
        row, new_status=None, owner_note="Called, waiting", owner_note_set=True
    )
    assert row.owner_note == "Called, waiting"
    service.apply_status_change(
        row, new_status=None, owner_note=None, owner_note_set=True
    )
    assert row.owner_note is None


# ─────────────────────────── owner API ───────────────────────────


async def test_owner_list_is_org_and_project_scoped():
    session = FakeSession()
    mine = session.seed(make_row())
    session.seed(make_row(organization_id=OTHER_ORG, dedupe_key="a" * 64))
    session.seed(make_row(project_id=OTHER_PROJECT, dedupe_key="b" * 64))
    rows = await booking_routes.list_booking_requests(
        q=None,
        status_=None,
        lead_id=None,
        limit=100,
        offset=0,
        _=None,
        pctx=PCTX,
        session=session,
    )
    assert [r.id for r in rows] == [mine.id]
    with pytest.raises(HTTPException) as exc:
        await booking_routes.list_booking_requests(
            q=None,
            status_="maybe",
            lead_id=None,
            limit=100,
            offset=0,
            _=None,
            pctx=PCTX,
            session=session,
        )
    assert exc.value.status_code == 422


async def test_owner_get_and_patch_foreign_row_is_404():
    session = FakeSession()
    foreign = session.seed(make_row(organization_id=OTHER_ORG, dedupe_key="c" * 64))
    with pytest.raises(HTTPException) as exc:
        await booking_routes.get_booking_request(
            foreign.id, _=None, pctx=PCTX, session=session
        )
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        await booking_routes.update_booking_request(
            foreign.id,
            BookingRequestUpdate(status="confirmed"),
            background_tasks=BackgroundTasks(),
            _=None,
            pctx=PCTX,
            session=session,
        )
    assert exc.value.status_code == 404
    assert foreign.status == "requested"


async def test_owner_patch_confirms_and_rejects_illegal_move():
    session = FakeSession()
    row = session.seed(make_row())
    read = await booking_routes.update_booking_request(
        row.id,
        BookingRequestUpdate(status="confirmed", owner_note="See you then"),
        background_tasks=BackgroundTasks(),
        _=None,
        pctx=PCTX,
        session=session,
    )
    assert read.status == "confirmed"
    assert read.scheduled_at == PREFERRED
    assert read.owner_note == "See you then"
    assert read.status_changed_by == USER
    with pytest.raises(HTTPException) as exc:
        await booking_routes.update_booking_request(
            row.id,
            BookingRequestUpdate(status="declined"),
            background_tasks=BackgroundTasks(),
            _=None,
            pctx=PCTX,
            session=session,
        )
    assert exc.value.status_code == 409


async def test_owner_reopen_colliding_with_newer_live_request_is_409():
    session = FakeSession()
    old = session.seed(make_row(status="declined"))
    session.seed(make_row())  # newer live request, same dedupe key
    with pytest.raises(HTTPException) as exc:
        await booking_routes.update_booking_request(
            old.id,
            BookingRequestUpdate(status="requested"),
            background_tasks=BackgroundTasks(),
            _=None,
            pctx=PCTX,
            session=session,
        )
    assert exc.value.status_code == 409


def test_owner_routes_require_leads_permissions():
    found = {}
    for route in booking_routes.router.routes:
        permissions = set()
        for dep in route.dependant.dependencies:
            for cell in dep.call.__closure__ or ():
                if isinstance(cell.cell_contents, str):
                    permissions.add(cell.cell_contents)
        for method in route.methods or set():
            found[(method, route.path)] = permissions
    assert Permission.LEADS_READ in found[("GET", "/api/booking-requests")]
    assert (
        Permission.LEADS_READ
        in found[("GET", "/api/booking-requests/{booking_request_id}")]
    )
    assert (
        Permission.LEADS_WRITE
        in found[("PATCH", "/api/booking-requests/{booking_request_id}")]
    )


# ─────────────────────────── public widget API ───────────────────────────


def _wire_public(monkeypatch, session: FakeSession) -> None:
    widget = SimpleNamespace(
        id=WIDGET, organization_id=ORG, project_id=PROJECT, agent_id=None
    )
    ws = SimpleNamespace(id=SESSION, conversation_id=None, last_active_at=None)

    async def load_widget(_session, _key, *, origin, referer):
        return widget

    async def authorized(_session, _widget, _visitor_id, _token):
        return ws

    monkeypatch.setattr(public_actions, "_load_live_widget", load_widget)
    monkeypatch.setattr(public_actions, "_authorized_visitor_session", authorized)
    monkeypatch.setattr(public_actions, "_check_ip_rate", lambda *a: None)
    monkeypatch.setattr(public_actions, "_check_rate", lambda *a: None)


_SUBMIT_PREFERRED = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()


async def _submit(session: FakeSession, background=None, **overrides):
    values = _payload(
        preferred_text=None,
        preferred_at=_SUBMIT_PREFERRED,
        email="visitor@example.com",
        phone=None,
    )
    values.update(overrides)
    payload = WidgetBookingRequest(**values)
    response = Response()
    result = await public_actions.widget_booking_request(
        payload,
        SimpleNamespace(headers={}),
        response,
        background if background is not None else BackgroundTasks(),
        origin=None,
        referer=None,
        session=session,
    )
    return result, response.status_code


async def test_public_capture_201_requested_then_200_deduped(monkeypatch):
    session = FakeSession()
    _wire_public(monkeypatch, session)
    result, code = await _submit(session, idempotency_key="form-1")
    assert code == 201
    assert result.status == "requested"
    assert result.deduped is False
    assert "not confirmed" in result.detail
    assert session.rows[0].organization_id == ORG
    assert session.rows[0].project_id == PROJECT
    assert [e.event for e in session.events] == [WidgetEventType.booking]

    again, code = await _submit(session, idempotency_key="form-1")
    assert code == 200
    assert again.deduped is True
    assert again.booking_request_id == result.booking_request_id
    assert len(session.rows) == 1


async def test_public_repeat_after_team_confirms_reports_confirmed(monkeypatch):
    session = FakeSession()
    _wire_public(monkeypatch, session)
    result, _ = await _submit(session)
    row = session.rows[0]
    assert result.status == "requested"  # capture alone never confirms
    await booking_routes.update_booking_request(
        row.id,
        BookingRequestUpdate(status="confirmed"),
        background_tasks=BackgroundTasks(),
        _=None,
        pctx=PCTX,
        session=session,
    )
    again, code = await _submit(session)
    assert code == 200
    assert again.status == "confirmed"
    assert again.scheduled_at is not None
    assert "confirmed by the business" in again.detail


async def test_public_invalid_contact_is_422_and_stores_nothing(monkeypatch):
    session = FakeSession()
    _wire_public(monkeypatch, session)
    with pytest.raises(HTTPException) as exc:
        await _submit(session, email="not-an-email")
    assert exc.value.status_code == 422
    assert session.rows == []


# ─────────────────────────── migration contract ───────────────────────────


def test_migration_0085_contract():
    spec = importlib.util.spec_from_file_location("booking_0085", MIGRATION)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == "0085_booking_requests"
    assert migration.down_revision == "0084_widget_dedupe_constraints"
    assert migration.TENANT_TABLES == ("booking_requests",)

    source = MIGRATION.read_text()
    for fragment in (
        "uq_booking_requests_live_dedupe",
        "uq_booking_requests_session_idempotency",
        "ck_booking_requests_status",
        "ck_booking_requests_preferred",
        "ck_booking_requests_contact",
        "ENABLE ROW LEVEL SECURITY",
        "FORCE ROW LEVEL SECURITY",
        "CREATE POLICY tenant_isolation",
        "app_current_org_id()",
        "GRANT SELECT, INSERT, UPDATE, DELETE",
    ):
        assert fragment in source

    model_indexes = {index.name for index in BookingRequest.__table__.indexes}
    assert {
        "uq_booking_requests_live_dedupe",
        "uq_booking_requests_session_idempotency",
    } <= model_indexes
    assert BookingRequest.__table__.c.organization_id.nullable is False
    assert BookingRequest.__table__.c.project_id.nullable is False


# ─────────────────────────── owner notifications ───────────────────────────


class NotifySession:
    """Recipients + actor lookup + commit counting for notification tests."""

    def __init__(self, recipients, actor_email=None):
        self._recipients = recipients
        self._actor_email = actor_email
        self.commits = 0

    async def execute(self, _stmt):
        return SimpleNamespace(all=lambda: [(e,) for e in self._recipients])

    async def scalar(self, _stmt):
        return self._actor_email

    async def commit(self):
        self.commits += 1


def _stub_mail(monkeypatch, sent, *, configured=True, result=True):
    monkeypatch.setattr(
        notifications.email_service, "delivery_configured", lambda: configured
    )

    def fake_send(**kwargs):
        sent.append(kwargs)
        return result(kwargs) if callable(result) else result

    monkeypatch.setattr(notifications.email_service, "send_email", fake_send)


async def test_created_notification_emails_owners_admins_once(monkeypatch):
    sent = []
    _stub_mail(monkeypatch, sent)
    row = make_row(contact_name="Test Visitor", notes="Window seat please")
    row.id = uuid.uuid4()
    session = NotifySession(["owner@example.com", "admin@example.com"])

    counts = await notifications.notify_booking_request_created(session, row)
    assert counts == {"sent": 2, "failed": 0, "skipped": 0, "no_recipients": 0}
    assert {call["to"] for call in sent} == {
        "owner@example.com",
        "admin@example.com",
    }
    for call in sent:
        assert call["template"] == "booking_alert.html"
        assert call["subject"] == "New booking request in OraOne"
        assert "not confirmed" in call["context"]["status_line"]
        assert "not confirmed until your team confirms" in call["context"]["intro"]
        assert call["context"]["service"] == "Haircut"
        assert "visitor@example.com" in call["context"]["contact"]
        assert call["idempotency_key"] == (
            f"booking-request:{row.id}:created:{call['to']}"
        )
    assert row.notification_log["created"]["addresses"] == [
        "admin@example.com",
        "owner@example.com",
    ]
    assert session.commits == 1

    # A repeat call (retry / re-run background task) sends nothing again.
    counts = await notifications.notify_booking_request_created(session, row)
    assert counts == {"sent": 0, "failed": 0, "skipped": 1, "no_recipients": 0}
    assert len(sent) == 2


async def test_created_notification_honest_noop_without_mail_or_recipients(
    monkeypatch,
):
    sent = []
    row = make_row()
    row.id = uuid.uuid4()

    _stub_mail(monkeypatch, sent, configured=False)
    counts = await notifications.notify_booking_request_created(
        NotifySession(["owner@example.com"]), row
    )
    assert counts["skipped"] == 1 and counts["sent"] == 0
    assert sent == []
    assert not row.notification_log

    _stub_mail(monkeypatch, sent, configured=True)
    counts = await notifications.notify_booking_request_created(NotifySession([]), row)
    assert counts["no_recipients"] == 1 and counts["sent"] == 0
    assert sent == []


async def test_created_notification_failure_is_not_recorded_and_retries(
    monkeypatch,
):
    sent = []
    row = make_row()
    row.id = uuid.uuid4()
    session = NotifySession(["owner@example.com", "admin@example.com"])

    _stub_mail(monkeypatch, sent, result=lambda kw: kw["to"] == "owner@example.com")
    counts = await notifications.notify_booking_request_created(session, row)
    assert counts["sent"] == 1 and counts["failed"] == 1
    assert row.notification_log["created"]["addresses"] == ["owner@example.com"]

    # The retry goes only to the address that failed before.
    sent.clear()
    _stub_mail(monkeypatch, sent, result=True)
    counts = await notifications.notify_booking_request_created(session, row)
    assert counts["sent"] == 1
    assert [call["to"] for call in sent] == ["admin@example.com"]
    assert row.notification_log["created"]["addresses"] == [
        "admin@example.com",
        "owner@example.com",
    ]


async def test_status_change_notification_excludes_actor_and_dedupes(monkeypatch):
    sent = []
    _stub_mail(monkeypatch, sent)
    row = make_row(status="confirmed", scheduled_at=PREFERRED)
    row.id = uuid.uuid4()
    session = NotifySession(
        ["owner@example.com", "admin@example.com"],
        actor_email="Owner@Example.com",
    )
    kwargs = dict(
        previous_status="requested",
        new_status="confirmed",
        changed_at=NOW,
        scheduled_at=PREFERRED,
        actor_user_id=USER,
    )

    counts = await notifications.notify_booking_request_status_changed(
        session, row, **kwargs
    )
    assert counts["sent"] == 1
    assert [call["to"] for call in sent] == ["admin@example.com"]
    assert sent[0]["subject"] == "Booking request confirmed in OraOne"
    assert sent[0]["context"]["status_line"].startswith("Confirmed for ")
    assert "moved from requested to confirmed" in sent[0]["context"]["intro"]

    # Retrying the same transition sends nothing; a later re-confirmation
    # (different changed_at) is a new event and notifies again.
    counts = await notifications.notify_booking_request_status_changed(
        session, row, **kwargs
    )
    assert counts["skipped"] == 1 and len(sent) == 1
    counts = await notifications.notify_booking_request_status_changed(
        session, row, **{**kwargs, "changed_at": NOW + timedelta(days=1)}
    )
    assert counts["sent"] == 1 and len(sent) == 2

    # A no-change call is a no-op.
    counts = await notifications.notify_booking_request_status_changed(
        session,
        row,
        previous_status="confirmed",
        new_status="confirmed",
        changed_at=NOW,
        actor_user_id=USER,
    )
    assert counts["skipped"] == 1 and len(sent) == 2


def test_booking_alert_template_renders_with_escaped_visitor_text():
    html = email_service.render(
        "booking_alert.html",
        "New booking request in OraOne",
        {
            "eyebrow": "Booking request",
            "heading": "New booking request",
            "intro": "A visitor asked to book.",
            "service": "<script>alert(1)</script>",
            "preferred": "tomorrow evening",
            "status_line": "Requested - not confirmed yet",
            "contact": "visitor@example.com",
            "notes": "No note was included.",
        },
    )
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "tomorrow evening" in html
    assert "not confirmed yet" in html


async def test_public_capture_schedules_notification_only_when_created(
    monkeypatch,
):
    session = FakeSession()
    _wire_public(monkeypatch, session)
    background = BackgroundTasks()
    result, code = await _submit(
        session, background=background, idempotency_key="form-notify-1"
    )
    assert code == 201
    assert len(background.tasks) == 1
    task = background.tasks[0]
    assert task.func is notifications.notify_booking_request_created_by_id
    assert task.args == (result.booking_request_id,)

    # The deduped repeat schedules no second alert.
    background = BackgroundTasks()
    _again, code = await _submit(
        session, background=background, idempotency_key="form-notify-1"
    )
    assert code == 200
    assert background.tasks == []


async def test_owner_patch_schedules_status_notification_only_on_change():
    session = FakeSession()
    row = session.seed(make_row())

    background = BackgroundTasks()
    await booking_routes.update_booking_request(
        row.id,
        BookingRequestUpdate(status="confirmed"),
        background_tasks=background,
        _=None,
        pctx=PCTX,
        session=session,
    )
    assert len(background.tasks) == 1
    task = background.tasks[0]
    assert task.func is notifications.notify_booking_request_status_changed_by_id
    assert task.args == (row.id,)
    assert task.kwargs["previous_status"] == "requested"
    assert task.kwargs["new_status"] == "confirmed"
    assert task.kwargs["actor_user_id"] == USER
    assert task.kwargs["scheduled_at"] == PREFERRED

    # Same-status retry and note-only edits schedule nothing.
    for payload in (
        BookingRequestUpdate(status="confirmed"),
        BookingRequestUpdate(owner_note="Called the visitor"),
    ):
        background = BackgroundTasks()
        await booking_routes.update_booking_request(
            row.id,
            payload,
            background_tasks=background,
            _=None,
            pctx=PCTX,
            session=session,
        )
        assert background.tasks == []


async def test_booking_notification_by_id_never_raises(monkeypatch):
    from app.database import session as db_session

    monkeypatch.setattr(db_session, "AsyncSessionLocal", None)
    counts = await notifications.notify_booking_request_created_by_id(uuid.uuid4())
    assert counts["skipped"] == 1 and counts["sent"] == 0

    def broken_factory():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(db_session, "AsyncSessionLocal", broken_factory)
    counts = await notifications.notify_booking_request_status_changed_by_id(
        uuid.uuid4(), previous_status="requested", new_status="confirmed"
    )
    assert counts["failed"] == 1 and counts["sent"] == 0


def test_migration_0087_booking_notification_log_contract():
    path = (
        BACKEND / "alembic" / "versions" / "20261224_0087_booking_notification_log.py"
    )
    spec = importlib.util.spec_from_file_location("booking_0087", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == "0087_booking_notification_log"
    assert migration.down_revision == "0086_newsletter_cooldown"

    source = path.read_text()
    assert '"notification_log"' in source
    assert "postgresql.JSONB()" in source
    assert 'op.drop_column("booking_requests", "notification_log")' in source
    column = BookingRequest.__table__.c.notification_log
    assert column.nullable is False


# ─────────────────── slot-conflict guard (owner confirm) ───────────────────


def _confirmed_at(moment, **overrides) -> BookingRequest:
    values = dict(
        status="confirmed",
        preferred_at=moment,
        scheduled_at=moment,
        dedupe_key=uuid.uuid4().hex + uuid.uuid4().hex,
    )
    values.update(overrides)
    return make_row(**values)


async def _patch(session, row, background=None, **payload):
    return await booking_routes.update_booking_request(
        row.id,
        BookingRequestUpdate(**payload),
        background_tasks=background if background is not None else BackgroundTasks(),
        _=None,
        pctx=PCTX,
        session=session,
    )


async def test_owner_confirm_overlapping_confirmed_booking_is_409():
    session = FakeSession()
    session.seed(_confirmed_at(PREFERRED))
    row = session.seed(
        make_row(
            preferred_at=PREFERRED + timedelta(minutes=30),
            dedupe_key="d" * 64,
        )
    )
    background = BackgroundTasks()
    with pytest.raises(HTTPException) as exc:
        await _patch(session, row, background, status="confirmed")
    assert exc.value.status_code == 409
    # Plain language naming the conflicting time and the way out.
    assert "already covers 24 Dec 2026, 12:00 UTC" in exc.value.detail
    assert "double-book" in exc.value.detail
    assert "override_slot_conflict" in exc.value.detail
    # Nothing mutated, nothing notified: no silent double-booking.
    assert row.status == "requested"
    assert row.scheduled_at is None
    assert background.tasks == []


async def test_owner_confirm_with_override_double_books_deliberately():
    session = FakeSession()
    session.seed(_confirmed_at(PREFERRED))
    row = session.seed(
        make_row(
            preferred_at=PREFERRED + timedelta(minutes=30),
            dedupe_key="e" * 64,
        )
    )
    audit_service._PENDING.clear()
    read = await _patch(session, row, status="confirmed", override_slot_conflict=True)
    assert read.status == "confirmed"
    assert read.scheduled_at == PREFERRED + timedelta(minutes=30)
    records = [r for r in audit_service._PENDING if r["resource"] == "booking_request"]
    assert records[-1]["meta"]["slot_conflict_override"] is True


async def test_owner_confirm_back_to_back_and_other_scopes_do_not_conflict():
    session = FakeSession()
    # Exactly one slot window later: back-to-back, not a conflict.
    session.seed(_confirmed_at(PREFERRED - service.BOOKING_SLOT_WINDOW))
    # Overlapping but not confirmed / other project / other org: no block.
    session.seed(
        make_row(status="requested", preferred_at=PREFERRED, dedupe_key="f" * 64)
    )
    session.seed(_confirmed_at(PREFERRED, project_id=OTHER_PROJECT))
    session.seed(_confirmed_at(PREFERRED, organization_id=OTHER_ORG))
    session.seed(
        make_row(status="cancelled", preferred_at=PREFERRED, dedupe_key="0" * 64)
    )
    row = session.seed(make_row(dedupe_key="1" * 64))
    read = await _patch(session, row, status="confirmed")
    assert read.status == "confirmed"
    assert read.scheduled_at == PREFERRED


async def test_owner_confirm_team_chosen_time_is_checked_in_its_timezone():
    session = FakeSession()
    session.seed(_confirmed_at(PREFERRED))
    row = session.seed(
        make_row(
            preferred_at=None,
            preferred_text="tomorrow afternoon",
            dedupe_key="2" * 64,
        )
    )
    ist = timezone(timedelta(hours=5, minutes=30))
    chosen = (PREFERRED + timedelta(minutes=15)).astimezone(ist)
    with pytest.raises(HTTPException) as exc:
        await _patch(session, row, status="confirmed", scheduled_at=chosen)
    assert exc.value.status_code == 409
    # Conflict named in the timezone the team picked the time in.
    assert "24 Dec 2026, 17:30 UTC+05:30" in exc.value.detail
    assert row.status == "requested"


async def test_owner_confirm_free_text_only_has_no_slot_to_conflict():
    session = FakeSession()
    session.seed(_confirmed_at(PREFERRED))
    row = session.seed(
        make_row(
            preferred_at=None,
            preferred_text="tomorrow evening",
            dedupe_key="3" * 64,
        )
    )
    read = await _patch(session, row, status="confirmed")
    assert read.status == "confirmed"
    assert read.scheduled_at is None


async def test_owner_reschedule_confirmed_into_conflict_is_409_then_override():
    session = FakeSession()
    session.seed(_confirmed_at(PREFERRED))
    row = session.seed(_confirmed_at(PREFERRED + timedelta(hours=3)))
    with pytest.raises(HTTPException) as exc:
        await _patch(session, row, scheduled_at=PREFERRED + timedelta(minutes=10))
    assert exc.value.status_code == 409
    assert row.scheduled_at == PREFERRED + timedelta(hours=3)
    # Note-only edit on an overridden overlap is never blocked.
    read = await _patch(
        session,
        row,
        scheduled_at=PREFERRED + timedelta(minutes=10),
        override_slot_conflict=True,
    )
    assert read.scheduled_at == PREFERRED + timedelta(minutes=10)
    read = await _patch(session, row, owner_note="Both can come")
    assert read.owner_note == "Both can come"


async def test_illegal_confirm_still_reports_transition_not_slot():
    session = FakeSession()
    session.seed(_confirmed_at(PREFERRED))
    row = session.seed(make_row(status="declined", dedupe_key="4" * 64))
    with pytest.raises(HTTPException) as exc:
        await _patch(session, row, status="confirmed")
    assert exc.value.status_code == 409
    assert "cannot move directly" in exc.value.detail


# ─────────────────────── visitor cancel ───────────────────────


async def _cancel(session, booking_id, background=None):
    return await public_actions.widget_booking_request_cancel(
        booking_id,
        WidgetBookingCancelRequest(public_key="pk_test", visitor_id="v_1"),
        SimpleNamespace(headers={}),
        background if background is not None else BackgroundTasks(),
        origin=None,
        referer=None,
        session=session,
    )


async def test_visitor_cancels_own_requested_booking(monkeypatch):
    session = FakeSession()
    _wire_public(monkeypatch, session)
    row = session.seed(make_row())
    audit_service._PENDING.clear()
    background = BackgroundTasks()
    result = await _cancel(session, row.id, background)
    assert result.status == "cancelled"
    assert result.already_cancelled is False
    assert "has been cancelled" in result.detail
    assert row.status == "cancelled"
    assert row.status_changed_at is not None
    assert row.status_changed_by is None  # never attributed to a team user
    assert [e.event for e in session.events] == [WidgetEventType.booking]
    assert session.events[0].event_metadata["visitor_cancelled"] is True
    # Owner notified through the existing status-change path.
    assert len(background.tasks) == 1
    task = background.tasks[0]
    assert task.func is notifications.notify_booking_request_status_changed_by_id
    assert task.args == (row.id,)
    assert task.kwargs["previous_status"] == "requested"
    assert task.kwargs["new_status"] == "cancelled"
    assert task.kwargs["changed_by_visitor"] is True
    assert task.kwargs["actor_user_id"] is None
    # Audit-logged as a visitor action.
    records = [r for r in audit_service._PENDING if r["resource"] == "booking_request"]
    assert len(records) == 1
    assert records[0]["user_id"] is None
    assert records[0]["meta"]["actor"] == "visitor"
    assert records[0]["meta"]["from_status"] == "requested"
    assert records[0]["meta"]["to_status"] == "cancelled"


async def test_visitor_cancel_is_idempotent_without_second_notification(
    monkeypatch,
):
    session = FakeSession()
    _wire_public(monkeypatch, session)
    row = session.seed(make_row())
    first = await _cancel(session, row.id)
    assert first.already_cancelled is False
    audit_service._PENDING.clear()
    background = BackgroundTasks()
    again = await _cancel(session, row.id, background)
    assert again.status == "cancelled"
    assert again.already_cancelled is True
    assert "already cancelled" in again.detail
    assert background.tasks == []
    assert len(session.events) == 1  # only the real cancel logged an event
    assert [
        r for r in audit_service._PENDING if r["resource"] == "booking_request"
    ] == []


async def test_visitor_cannot_cancel_another_visitors_booking(monkeypatch):
    session = FakeSession()
    _wire_public(monkeypatch, session)
    other_session = uuid.UUID("77777777-7777-7777-7777-777777777777")
    row = session.seed(make_row(widget_session_id=other_session))
    background = BackgroundTasks()
    with pytest.raises(HTTPException) as exc:
        await _cancel(session, row.id, background)
    # Indistinguishable from a missing booking: existence never leaks.
    assert exc.value.status_code == 404
    assert row.status == "requested"
    assert background.tasks == []
    with pytest.raises(HTTPException) as exc:
        await _cancel(session, uuid.uuid4())
    assert exc.value.status_code == 404


async def test_visitor_cannot_cancel_confirmed_or_declined(monkeypatch):
    session = FakeSession()
    _wire_public(monkeypatch, session)
    confirmed = session.seed(_confirmed_at(PREFERRED, widget_session_id=SESSION))
    background = BackgroundTasks()
    with pytest.raises(HTTPException) as exc:
        await _cancel(session, confirmed.id, background)
    assert exc.value.status_code == 409
    assert "already confirmed" in exc.value.detail
    assert "contact the business" in exc.value.detail
    assert confirmed.status == "confirmed"
    assert background.tasks == []

    declined = session.seed(make_row(status="declined", dedupe_key="5" * 64))
    with pytest.raises(HTTPException) as exc:
        await _cancel(session, declined.id)
    assert exc.value.status_code == 409
    assert "already declined" in exc.value.detail
    assert declined.status == "declined"


async def test_visitor_cancel_uses_create_guards(monkeypatch):
    session = FakeSession()
    _wire_public(monkeypatch, session)
    row = session.seed(make_row())
    calls = []
    monkeypatch.setattr(
        public_actions,
        "_check_ip_rate",
        lambda _req, _widget, route: calls.append(("ip", route)),
    )
    monkeypatch.setattr(
        public_actions,
        "_check_rate",
        lambda _widget, visitor: calls.append(("visitor", visitor)),
    )

    async def denied(_session, _widget, _visitor_id, _token):
        raise HTTPException(403, "A valid widget session token is required.")

    monkeypatch.setattr(public_actions, "_authorized_visitor_session", denied)
    with pytest.raises(HTTPException) as exc:
        await _cancel(session, row.id)
    assert exc.value.status_code == 403
    assert calls == [("ip", "booking-request-cancel"), ("visitor", "v_1")]
    assert row.status == "requested"


async def test_visitor_cancel_notification_wording(monkeypatch):
    sent = []
    _stub_mail(monkeypatch, sent)
    row = make_row(status="cancelled")
    row.id = uuid.uuid4()
    session = NotifySession(["owner@example.com", "admin@example.com"])
    counts = await notifications.notify_booking_request_status_changed(
        session,
        row,
        previous_status="requested",
        new_status="cancelled",
        changed_at=NOW,
        changed_by_visitor=True,
    )
    # Nobody excluded: the visitor is not an owner/admin.
    assert counts["sent"] == 2
    assert sent[0]["subject"] == "Booking request cancelled in OraOne"
    assert "The visitor cancelled their booking request" in sent[0]["context"]["intro"]
    assert sent[0]["context"]["status_line"] == "Cancelled"
