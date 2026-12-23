"""Widget lead/escalation dedupe is enforced by the database.

No PostgreSQL here: a fake session enforces the same partial unique
indexes migration 0084 creates (one live lead per conversation, one
open lead per widget visitor session without a conversation, one open
escalation per such session) and raises ``IntegrityError`` on flush
exactly where PostgreSQL would. A "concurrent winner" row can be hidden
from look-ups until the loser's flush fails, which reproduces two
simultaneous submissions that both miss the look-up: the loser must
enrich/refresh the winner in place and report ``created=False`` so the
caller does not notify twice. The indexes themselves are only provable
against PostgreSQL (CI / deployed database).
"""

from __future__ import annotations

import importlib.util
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

from app.database.models.escalation import Escalation, EscalationStatus
from app.database.models.lead import Lead, LeadStatus
from app.services import escalation_service, lead_service

BACKEND = Path(__file__).resolve().parents[1]
ORG = uuid.uuid4()
WIDGET = uuid.uuid4()
PROJECT = uuid.uuid4()
BASE_TIME = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


class FakeDB:
    """In-memory session enforcing the migration-0084 unique indexes."""

    def __init__(self):
        self.rows: list = []
        self.pending: list = []
        self.hidden_ids: set = set()
        self._seq = 0

    # -- session surface -------------------------------------------------
    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if getattr(obj, "created_at", None) is None:
            self._seq += 1
            obj.created_at = BASE_TIME + timedelta(seconds=self._seq)
        self.pending.append(obj)

    async def flush(self):
        self._validate(self.rows + self.pending)
        self.rows.extend(self.pending)
        self.pending = []

    async def commit(self):
        await self.flush()

    def begin_nested(self):
        db = self

        @asynccontextmanager
        async def _savepoint():
            snapshot = [(row, dict(row.__dict__)) for row in db.rows]
            pending_before = list(db.pending)
            try:
                yield db
            except Exception:
                for row, state in snapshot:
                    row.__dict__.clear()
                    row.__dict__.update(state)
                db.pending = pending_before
                raise

        return _savepoint()

    async def scalar(self, stmt):
        entity = stmt.column_descriptions[0].get("entity")
        sql = str(stmt)
        params = list(stmt.compile().params.values())
        uuids = [p for p in params if isinstance(p, uuid.UUID)]
        visible = [r for r in self.rows if r.id not in self.hidden_ids]
        rows = [r for r in visible if isinstance(r, entity)]
        rows.sort(key=lambda r: r.created_at or BASE_TIME, reverse=True)
        if entity is Lead:
            return self._lead_scalar(rows, sql, params, uuids)
        if entity is Escalation:
            return self._escalation_scalar(rows, sql, uuids)
        return None

    # -- look-ups, mirroring each service query's filters ----------------
    def _lead_scalar(self, rows, sql, params, uuids):
        open_only = "status NOT IN" in sql

        def usable(row):
            if row.deleted_at is not None:
                return False
            if open_only and row.status in (LeadStatus.won, LeadStatus.lost):
                return False
            return True

        if "leads.widget_session_id =" in sql:
            session_id = next(u for u in uuids if u != ORG)
            return next(
                (
                    r
                    for r in rows
                    if usable(r)
                    and r.organization_id == ORG
                    and r.widget_session_id == session_id
                    and r.conversation_id is None
                ),
                None,
            )
        if "extra ->>" in sql:
            stamp = next(p for p in params if isinstance(p, str) and len(p) == 36)
            return next(
                (
                    r
                    for r in rows
                    if usable(r)
                    and r.organization_id == ORG
                    and r.widget_id == WIDGET
                    and r.conversation_id is None
                    and (r.extra or {}).get("widget_session_id") == stamp
                ),
                None,
            )
        if "lower(leads.email)" in sql or "leads.phone IN" in sql:
            emails = [p for p in params if isinstance(p, str) and "@" in p]
            phones = [p for p in params if isinstance(p, (list, tuple))]
            flat_phones = [x for group in phones for x in group]
            return next(
                (
                    r
                    for r in rows
                    if usable(r)
                    and r.organization_id == ORG
                    and r.widget_id == WIDGET
                    and r.conversation_id is None
                    and r.source == "widget"
                    and (
                        (r.email and r.email.lower() in emails)
                        or (r.phone and r.phone in flat_phones)
                    )
                ),
                None,
            )
        if "leads.conversation_id =" in sql:
            conversation_id = next(u for u in uuids if u != ORG)
            return next(
                (
                    r
                    for r in rows
                    if usable(r)
                    and r.organization_id == ORG
                    and r.conversation_id == conversation_id
                ),
                None,
            )
        return None

    def _escalation_scalar(self, rows, sql, uuids):
        def usable(row):
            return row.status != EscalationStatus.resolved

        if "escalations.widget_session_id =" in sql:
            session_id = uuids[0]
            return next(
                (
                    r
                    for r in rows
                    if usable(r)
                    and r.widget_session_id == session_id
                    and r.conversation_id is None
                ),
                None,
            )
        if "escalations.conversation_id =" in sql:
            conversation_id = uuids[0]
            return next(
                (r for r in rows if usable(r) and r.conversation_id == conversation_id),
                None,
            )
        return None

    # -- the unique indexes ----------------------------------------------
    def _validate(self, objects):
        def check(keys, label):
            seen = {}
            for obj, key in keys:
                if key is None:
                    continue
                if key in seen and seen[key] is not obj:
                    # The concurrent winner has committed by the time
                    # the loser is told; it is visible from now on.
                    self.hidden_ids.clear()
                    raise IntegrityError(label, {}, Exception("unique violation"))
                seen[key] = obj

        leads = [o for o in objects if isinstance(o, Lead)]
        check(
            [
                (
                    lead,
                    lead.conversation_id
                    if lead.conversation_id is not None and lead.deleted_at is None
                    else None,
                )
                for lead in leads
            ],
            "uq_leads_one_per_conversation",
        )
        check(
            [
                (
                    lead,
                    lead.widget_session_id
                    if lead.widget_session_id is not None
                    and lead.conversation_id is None
                    and lead.deleted_at is None
                    and lead.status not in (LeadStatus.won, LeadStatus.lost)
                    else None,
                )
                for lead in leads
            ],
            "uq_leads_one_open_per_widget_session",
        )
        escalations = [o for o in objects if isinstance(o, Escalation)]
        check(
            [
                (
                    row,
                    row.conversation_id
                    if row.conversation_id is not None
                    and row.status != EscalationStatus.resolved
                    else None,
                )
                for row in escalations
            ],
            "uq_escalations_one_open_per_conversation",
        )
        check(
            [
                (
                    row,
                    row.widget_session_id
                    if row.widget_session_id is not None
                    and row.conversation_id is None
                    and row.status != EscalationStatus.resolved
                    else None,
                )
                for row in escalations
            ],
            "uq_escalations_one_open_per_widget_session",
        )

    # -- helpers -----------------------------------------------------------
    def seed(self, row, *, hidden=False):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        if getattr(row, "created_at", None) is None:
            self._seq += 1
            row.created_at = BASE_TIME + timedelta(seconds=self._seq)
        self.rows.append(row)
        if hidden:
            self.hidden_ids.add(row.id)
        return row

    def leads(self):
        return [r for r in self.rows if isinstance(r, Lead)]

    def escalations(self):
        return [r for r in self.rows if isinstance(r, Escalation)]


@pytest.fixture
def db(monkeypatch):
    fired = []

    async def fire(session, lead):
        fired.append(lead.id)
        return []

    monkeypatch.setattr(lead_service.workflow_triggers, "fire_lead_created", fire)
    fake = FakeDB()
    fake.fired = fired
    return fake


async def _capture(db, session_id, conversation_id=None, **over):
    kwargs = dict(
        organization_id=ORG,
        project_id=PROJECT,
        conversation_id=conversation_id,
        widget_id=WIDGET,
        widget_session_id=session_id,
        email="a@example.com",
    )
    kwargs.update(over)
    return await lead_service.capture_widget_lead(db, **kwargs)


def _lead_row(**over):
    base = dict(
        organization_id=ORG,
        project_id=PROJECT,
        widget_id=WIDGET,
        email="a@example.com",
        source="widget",
        status=LeadStatus.new,
        score=30,
        extra={},
    )
    base.update(over)
    return Lead(**base)


def _escalation_row(**over):
    base = dict(
        organization_id=ORG,
        project_id=PROJECT,
        channel="chat",
        question="first",
        status=EscalationStatus.open,
        notify_status="pending",
        notify_attempts=0,
        next_attempt_at=BASE_TIME,
    )
    base.update(over)
    return Escalation(**base)


# ── leads ────────────────────────────────────────────────────────────────


async def test_repeat_session_lead_enriches_and_creates_once(db):
    session_id = uuid.uuid4()
    lead, created = await _capture(db, session_id)
    assert created is True
    assert lead.widget_session_id == session_id
    assert lead.extra["widget_session_id"] == str(session_id)

    again, created = await _capture(db, session_id, phone="+919999999999")
    assert created is False
    assert again is lead
    assert lead.phone == "+919999999999"
    assert len(db.leads()) == 1
    assert db.fired == [lead.id], "workflow trigger fires only for the new lead"


async def test_simultaneous_session_leads_produce_one_row(db):
    session_id = uuid.uuid4()
    winner = db.seed(_lead_row(widget_session_id=session_id), hidden=True)

    lead, created = await _capture(db, session_id, phone="+919999999999")
    assert created is False, "the race loser must not report a new lead"
    assert lead is winner
    assert winner.phone == "+919999999999", "loser enriches the winner in place"
    assert db.leads() == [winner]
    assert db.fired == [], "no second lead-created trigger for the loser"


async def test_simultaneous_conversation_leads_produce_one_row(db):
    conversation_id = uuid.uuid4()
    winner = db.seed(_lead_row(conversation_id=conversation_id), hidden=True)

    lead, created = await _capture(
        db, uuid.uuid4(), conversation_id=conversation_id, phone="+919999999999"
    )
    assert created is False
    assert lead is winner
    assert winner.phone == "+919999999999"
    assert db.leads() == [winner]
    assert db.fired == []


async def test_upsert_conversation_lead_losing_race_enriches_winner(db):
    conversation_id = uuid.uuid4()
    winner = db.seed(
        _lead_row(conversation_id=conversation_id, email=None), hidden=True
    )

    lead = await lead_service.upsert_conversation_lead(
        db,
        organization_id=ORG,
        conversation_id=conversation_id,
        email="a@example.com",
        source="chat",
    )
    assert lead is winner
    assert winner.email == "a@example.com"
    assert db.leads() == [winner]


async def test_legacy_contact_lead_is_stamped_on_enrich(db):
    session_id = uuid.uuid4()
    legacy = db.seed(_lead_row())
    lead, created = await _capture(db, session_id, phone="+919999999999")
    assert created is False
    assert lead is legacy
    assert legacy.widget_session_id == session_id
    assert legacy.phone == "+919999999999"
    assert len(db.leads()) == 1


async def test_legacy_stamp_race_enriches_winner_and_rolls_back(db):
    session_id = uuid.uuid4()
    legacy = db.seed(_lead_row())
    winner = db.seed(
        _lead_row(widget_session_id=session_id, email="a@example.com"),
        hidden=True,
    )
    lead, created = await _capture(db, session_id, phone="+919999999999")
    assert created is False
    assert lead is winner
    assert winner.phone == "+919999999999"
    assert legacy.widget_session_id is None, "losing stamp is rolled back"
    assert len(db.leads()) == 2


async def test_won_session_lead_does_not_block_new_enquiry(db):
    session_id = uuid.uuid4()
    db.seed(_lead_row(widget_session_id=session_id, status=LeadStatus.won))
    lead, created = await _capture(db, session_id)
    assert created is True
    assert len(db.leads()) == 2


async def test_conflict_without_visible_winner_reraises(db):
    session_id = uuid.uuid4()
    # Same session stamp under another organization: the index still
    # blocks the insert, but no winner is visible to this organization,
    # so the error must surface instead of being swallowed.
    db.seed(_lead_row(organization_id=uuid.uuid4(), widget_session_id=session_id))
    with pytest.raises(IntegrityError):
        await _capture(db, session_id)


# ── escalations ──────────────────────────────────────────────────────────


async def _escalate(db, session_id=None, conversation_id=None, **over):
    kwargs = dict(
        organization_id=ORG,
        project_id=PROJECT,
        channel="chat",
        question="help",
        conversation_id=conversation_id,
        widget_session_id=session_id,
        email="a@example.com",
    )
    kwargs.update(over)
    return await escalation_service.create_escalation_outcome(db, **kwargs)


async def test_repeat_session_escalation_refreshes_open_item(db):
    session_id = uuid.uuid4()
    row, created = await _escalate(db, session_id)
    assert created is True
    assert row.widget_session_id == session_id

    again, created = await _escalate(db, session_id, question="still waiting")
    assert created is False
    assert again is row
    assert row.question == "still waiting"
    assert len(db.escalations()) == 1


async def test_simultaneous_session_escalations_produce_one_row(db):
    session_id = uuid.uuid4()
    winner = db.seed(_escalation_row(widget_session_id=session_id), hidden=True)

    row, created = await _escalate(db, session_id, question="second request")
    assert created is False
    assert row is winner
    assert winner.question == "second request"
    assert db.escalations() == [winner]


async def test_simultaneous_conversation_escalations_produce_one_row(db):
    conversation_id = uuid.uuid4()
    winner = db.seed(_escalation_row(conversation_id=conversation_id), hidden=True)
    row, created = await _escalate(
        db, uuid.uuid4(), conversation_id=conversation_id, question="again"
    )
    assert created is False
    assert row is winner
    assert row.widget_session_id is None, "conversation items carry no session stamp"
    assert db.escalations() == [winner]


async def test_resolved_session_escalation_does_not_block_new_request(db):
    session_id = uuid.uuid4()
    db.seed(
        _escalation_row(widget_session_id=session_id, status=EscalationStatus.resolved)
    )
    row, created = await _escalate(db, session_id)
    assert created is True
    assert len(db.escalations()) == 2


# ── migration / model agreement ──────────────────────────────────────────


def test_migration_0084_creates_the_dedupe_indexes():
    path = BACKEND / "alembic/versions/20261223_0084_widget_dedupe_constraints.py"
    spec = importlib.util.spec_from_file_location("migration_0084", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == "0084_widget_dedupe_constraints"
    assert migration.down_revision == "0083_conversation_share_expiry"
    source = path.read_text()
    for name in (
        "uq_leads_one_per_conversation",
        "uq_leads_one_open_per_widget_session",
        "uq_escalations_one_open_per_widget_session",
    ):
        assert name in source

    lead_indexes = {index.name for index in Lead.__table__.indexes}
    escalation_indexes = {index.name for index in Escalation.__table__.indexes}
    assert "uq_leads_one_per_conversation" in lead_indexes
    assert "uq_leads_one_open_per_widget_session" in lead_indexes
    assert "uq_escalations_one_open_per_widget_session" in escalation_indexes
    for table in (Lead.__table__, Escalation.__table__):
        for index in table.indexes:
            if index.name and index.name.startswith("uq_"):
                assert index.unique
                assert index.dialect_options["postgresql"]["where"] is not None
