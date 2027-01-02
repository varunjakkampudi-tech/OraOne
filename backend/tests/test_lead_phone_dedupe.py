"""Regression: one open lead per organization + normalized phone number.

The voice flow captures a lead per call conversation, so a caller who
already existed as a consented (imported) lead got a second, cold,
consent-less lead for the same phone number. Capture must instead
merge into the existing open lead for that organization and normalized
phone number, preserving its consent record, whatever surface (voice,
chat, widget, manual, import) sees the person next.

No PostgreSQL here: the fake session enforces the partial unique
indexes that exist today (one live lead per conversation, one open
lead per widget session) and answers the service's look-ups from its
rows, including a "concurrent winner" hidden from look-ups until the
loser's flush fails. The per-phone advisory lock that serialises
capture on PostgreSQL is asserted from the statements it issues.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.database.models.lead import Lead, LeadStatus, LeadTemperature
from app.services import lead_import_service, lead_service

ORG = uuid.uuid4()
OTHER_ORG = uuid.uuid4()
PROJECT = uuid.uuid4()
BASE_TIME = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)

CONSENT_EXTRA = {
    "consent": "granted",
    "consent_source": "import_csv",
    "consent_recorded_at": "2026-12-20T09:00:00+00:00",
    "consent_note": "Imported consent, confirm the source",
}


class FakeDB:
    """In-memory session answering lead look-ups and enforcing uniques."""

    def __init__(self, *, dialect: str | None = None):
        self.rows: list = []
        self.pending: list = []
        self.hidden_ids: set = set()
        self.executed: list = []
        self._seq = 0
        self.bind = (
            SimpleNamespace(dialect=SimpleNamespace(name=dialect)) if dialect else None
        )
        self.info: dict = {}

    # -- session surface -------------------------------------------------
    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if getattr(obj, "created_at", None) is None:
            self._seq += 1
            obj.created_at = BASE_TIME + timedelta(seconds=self._seq)
        self.pending.append(obj)

    def add_all(self, objs):
        for obj in objs:
            self.add(obj)

    async def flush(self):
        self._validate(self.rows + self.pending)
        self.rows.extend(self.pending)
        self.pending = []

    async def commit(self):
        await self.flush()

    async def rollback(self):
        self.pending = []

    async def execute(self, statement, params=None):
        self.executed.append((str(statement), params))
        # Import existing-key look-up selects (email, phone) pairs.
        rows = [
            (row.email, row.phone)
            for row in self.rows
            if isinstance(row, Lead) and row.deleted_at is None
        ]
        return SimpleNamespace(all=lambda: rows, rowcount=0)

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
        sql = str(stmt)
        params = list(stmt.compile().params.values())
        uuids = [p for p in params if isinstance(p, uuid.UUID)]
        visible = [
            r for r in self.rows if isinstance(r, Lead) and r.id not in self.hidden_ids
        ]
        # Oldest first: the canonical lead a merge should attach to.
        visible.sort(key=lambda r: (r.created_at or BASE_TIME, str(r.id)))
        open_only = "status NOT IN" in sql

        def usable(row):
            if row.deleted_at is not None:
                return False
            if open_only and row.status in (LeadStatus.won, LeadStatus.lost):
                return False
            return True

        if "leads.conversation_id =" in sql:
            conversation_id = next(u for u in uuids if u != ORG)
            return next(
                (
                    r
                    for r in visible
                    if usable(r)
                    and r.organization_id == ORG
                    and r.conversation_id == conversation_id
                ),
                None,
            )
        if "leads.phone IN" in sql or "regexp_replace" in sql:
            lists = [p for p in params if isinstance(p, (list, tuple))]
            flat = [str(x) for group in lists for x in group]
            org = uuids[0] if uuids else ORG
            return next(
                (
                    r
                    for r in visible
                    if usable(r)
                    and r.organization_id == org
                    and r.phone is not None
                    and (
                        r.phone in flat
                        or "".join(ch for ch in r.phone if ch.isdigit()) in flat
                    )
                ),
                None,
            )
        return None

    # -- unique indexes ---------------------------------------------------
    def _validate(self, objects):
        def check(keys, label):
            seen = {}
            for obj, key in keys:
                if key is None:
                    continue
                if key in seen and seen[key] is not obj:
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


@pytest.fixture
def db(monkeypatch):
    fired = []

    async def fire(session, lead):
        fired.append(lead.id)
        return []

    monkeypatch.setattr(lead_service.workflow_triggers, "fire_lead_created", fire)
    monkeypatch.setattr(
        lead_import_service.workflow_triggers, "fire_lead_created", fire
    )
    fake = FakeDB()
    fake.fired = fired
    return fake


def _imported_lead(**over) -> Lead:
    base = dict(
        organization_id=ORG,
        project_id=PROJECT,
        name="Ada",
        phone="9876543210",  # national form, as a CSV import stores it
        source="import",
        status=LeadStatus.new,
        temperature=LeadTemperature.warm,
        score=30,
        extra=dict(CONSENT_EXTRA),
    )
    base.update(over)
    return Lead(**base)


# ── normalization ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "raw",
    [
        "+919876543210",
        "+91 98765 43210",
        "919876543210",
        "0091 98765 43210",
        "09876543210",
        "9876543210",
        "whatsapp:+919876543210",
    ],
)
def test_normalize_phone_key_unifies_indian_forms(raw):
    assert lead_service.normalize_phone_key(raw) == "919876543210"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("+1 (415) 555-0123", "14155550123"),
        ("0044 20 7946 0958", "442079460958"),
        ("415.555.0123", "4155550123"),
        (None, None),
        ("", None),
        ("12345", None),
    ],
)
def test_normalize_phone_key_other_forms(raw, expected):
    assert lead_service.normalize_phone_key(raw) == expected


# ── the reported bug: voice capture duplicates a consented lead ──────────


async def test_voice_capture_merges_into_consented_imported_lead(db):
    existing = db.seed(_imported_lead())
    conversation_id = uuid.uuid4()

    lead = await lead_service.upsert_conversation_lead(
        db,
        organization_id=ORG,
        project_id=PROJECT,
        conversation_id=conversation_id,
        phone="+919876543210",  # Twilio form of the same number
        intent="pricing",
        message="What is the price?",
        source="voice",
    )
    await db.flush()

    assert lead is existing
    assert db.leads() == [existing], "no second cold lead for the same phone"
    # Consent record is preserved exactly, not reset to unknown.
    for key, value in CONSENT_EXTRA.items():
        assert existing.extra[key] == value
    # The call attaches to the lead instead of orphaning a duplicate.
    assert existing.conversation_id == conversation_id
    assert existing.source == "import"
    assert db.fired == [], "merging must not fire lead-created again"


async def test_second_call_attaches_without_stealing_first_conversation(db):
    existing = db.seed(_imported_lead(conversation_id=uuid.uuid4()))
    first_conversation = existing.conversation_id
    second_conversation = uuid.uuid4()

    lead = await lead_service.upsert_conversation_lead(
        db,
        organization_id=ORG,
        conversation_id=second_conversation,
        phone="+91 98765 43210",
        message="Calling again",
        source="voice",
    )
    await db.flush()

    assert lead is existing
    assert db.leads() == [existing]
    assert existing.conversation_id == first_conversation
    assert existing.extra["last_conversation_id"] == str(second_conversation)
    for key, value in CONSENT_EXTRA.items():
        assert existing.extra[key] == value


async def test_conversation_lead_folds_into_consented_phone_lead(db):
    """Chat lead created before the phone was known, then form submits it."""
    existing = db.seed(_imported_lead())
    conversation_id = uuid.uuid4()
    chat_lead = db.seed(
        _imported_lead(
            conversation_id=conversation_id,
            phone=None,
            name=None,
            source="chat",
            status=LeadStatus.qualified,
            extra={},
        )
    )

    lead = await lead_service.upsert_conversation_lead(
        db,
        organization_id=ORG,
        conversation_id=conversation_id,
        phone="+919876543210",
        message="Please share pricing",
        source="chat",
    )
    await db.flush()

    assert lead is existing
    assert chat_lead.deleted_at is not None, "duplicate is retired, not left open"
    assert [row for row in db.leads() if row.deleted_at is None] == [existing]
    assert existing.conversation_id == conversation_id
    assert existing.status == LeadStatus.qualified, "pipeline progress survives"
    assert existing.extra["consent"] == "granted"


async def test_same_phone_in_another_organization_is_a_separate_lead(db):
    db.seed(_imported_lead(organization_id=OTHER_ORG))

    lead = await lead_service.upsert_conversation_lead(
        db,
        organization_id=ORG,
        conversation_id=uuid.uuid4(),
        phone="+919876543210",
        source="voice",
    )
    await db.flush()

    assert lead.organization_id == ORG
    assert len(db.leads()) == 2
    assert lead.extra.get("consent") is None


async def test_closed_lead_starts_fresh_but_consent_carries_over(db):
    db.seed(_imported_lead(status=LeadStatus.won))

    lead = await lead_service.upsert_conversation_lead(
        db,
        organization_id=ORG,
        conversation_id=uuid.uuid4(),
        phone="+919876543210",
        message="New enquiry",
        source="voice",
    )
    await db.flush()

    assert len(db.leads()) == 2, "a won lead is closed history"
    assert lead.status == LeadStatus.new
    for key, value in CONSENT_EXTRA.items():
        assert lead.extra[key] == value


async def test_denied_consent_and_opt_out_carry_over_to_fresh_lead(db):
    db.seed(
        _imported_lead(
            status=LeadStatus.lost,
            extra={"consent": "denied", "opted_out": True},
        )
    )

    lead = await lead_service.create_lead(
        db,
        organization_id=ORG,
        phone="09876543210",
        source="manual",
    )
    await db.flush()

    assert lead.extra["consent"] == "denied"
    assert lead.extra["opted_out"] is True


async def test_manual_create_merges_into_open_lead(db):
    existing = db.seed(_imported_lead())

    lead = await lead_service.create_lead(
        db,
        organization_id=ORG,
        phone="+919876543210",
        name="Ada Lovelace",
        source="manual",
    )
    await db.flush()

    assert lead is existing
    assert db.leads() == [existing]
    assert existing.extra["consent"] == "granted"


async def test_widget_capture_merges_into_consented_lead(db):
    existing = db.seed(_imported_lead())

    lead, created = await lead_service.capture_widget_lead(
        db,
        organization_id=ORG,
        project_id=PROJECT,
        conversation_id=None,
        widget_id=uuid.uuid4(),
        widget_session_id=uuid.uuid4(),
        phone="0091 98765 43210",
        message="Please call me",
    )
    await db.flush()

    assert lead is existing
    assert created is False
    assert db.leads() == [existing]
    assert existing.extra["consent"] == "granted"


async def test_concurrent_voice_captures_converge_on_one_lead(db, monkeypatch):
    """Two simultaneous first calls for one number: one lead wins.

    The winner is hidden from the loser's phone look-up (it has not
    committed yet); the loser must still not leave a duplicate behind
    once both transactions settle. On PostgreSQL the per-phone
    advisory lock serialises the look-up + insert; here the hidden
    winner plus the conversation unique index reproduce the race the
    service already handles, and the lock statement is asserted in
    ``test_capture_takes_per_phone_advisory_lock_on_postgres``.
    """
    conversation_id = uuid.uuid4()
    winner = db.seed(
        _imported_lead(conversation_id=conversation_id, source="voice", extra={}),
        hidden=True,
    )

    lead = await lead_service.upsert_conversation_lead(
        db,
        organization_id=ORG,
        conversation_id=conversation_id,
        phone="+919876543210",
        message="Hello",
        source="voice",
    )
    await db.flush()

    assert lead is winner
    assert db.leads() == [winner]


async def test_capture_takes_per_phone_advisory_lock_on_postgres(monkeypatch):
    async def fire(session, lead):
        return []

    monkeypatch.setattr(lead_service.workflow_triggers, "fire_lead_created", fire)
    pg_db = FakeDB(dialect="postgresql")
    pg_db.seed(_imported_lead())

    lead = await lead_service.upsert_conversation_lead(
        pg_db,
        organization_id=ORG,
        conversation_id=uuid.uuid4(),
        phone="+919876543210",
        source="voice",
    )

    assert lead.extra["consent"] == "granted"
    locks = [sql for sql, _ in pg_db.executed if "pg_advisory_xact_lock" in sql]
    assert len(locks) == 1


# ── import cases ──────────────────────────────────────────────────────────


async def test_import_classifies_national_form_as_duplicate_of_intl_lead(db):
    db.seed(_imported_lead(phone="+919876543210"))
    parsed = lead_import_service.prepare_import(
        b"Name,Phone,Consent\nAda,9876543210,yes\n", "contacts.csv"
    )

    await lead_import_service.classify_rows(db, organization_id=ORG, parsed=parsed)

    assert parsed.rows[0].status == lead_import_service.ROW_DUPLICATE_EXISTING


async def test_import_save_rechecks_and_skips_lead_created_after_classify(db):
    """A voice lead created between classify and save must not duplicate."""
    parsed = lead_import_service.prepare_import(
        b"Name,Phone,Consent\nAda,9876543210,yes\n", "contacts.csv"
    )
    await lead_import_service.classify_rows(db, organization_id=ORG, parsed=parsed)
    assert parsed.rows[0].status == lead_import_service.ROW_VALID

    # The person calls (or is captured) before the import commits.
    voice_lead = db.seed(
        _imported_lead(phone="+919876543210", source="voice", extra={})
    )

    _upload_id, saved = await lead_import_service.save_valid_rows(
        db,
        organization_id=ORG,
        project_id=PROJECT,
        user_id=uuid.uuid4(),
        parsed=parsed,
    )
    await db.flush()

    assert saved == 0
    assert db.leads() == [voice_lead]
    # The import's consent assertion lands on the surviving lead
    # instead of being lost with the skipped duplicate row.
    assert voice_lead.extra["consent"] == "granted"
    assert voice_lead.extra["consent_source"] == "import_csv"
