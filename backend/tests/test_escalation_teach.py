"""Teach-from-escalation: one tap turns an unanswered question into knowledge.

Covers the Q&A document ingest through the real SQL (in-memory
SQLite facade, same pattern as the privacy-request suite): automatic
knowledge-base selection/creation, tenant and project scoping of a
chosen base, scrubbing, idempotent repeat, different-answer conflict,
resolve-on-teach, human-reply suggestion (never internal notes), the
route's audit record without question/answer/contact text, and the
migration shape.
"""

from __future__ import annotations

import importlib.util
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN202
    # Test-only: JSONB columns are JSON on the SQLite copy.
    return "JSON"


from app.database.models.conversation import Conversation
from app.database.models.document import Document, DocumentStatus
from app.database.models.escalation import Escalation
from app.database.models.knowledge_base import KnowledgeBase, KnowledgeBaseStatus
from app.database.models.message import Message, MessageSender
from app.database.models.webhook import WebhookOutbox
from app.services import escalation_teach

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2027, 1, 2, 10, 0, tzinfo=timezone.utc)
ORG = uuid.uuid4()
OTHER_ORG = uuid.uuid4()
PROJECT = uuid.uuid4()
OTHER_PROJECT = uuid.uuid4()
USER = uuid.uuid4()


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        for model in (
            Escalation,
            KnowledgeBase,
            Document,
            Conversation,
            Message,
            WebhookOutbox,
        ):
            model.__table__.create(engine)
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

    async def flush(self):
        self._session.flush()

    async def commit(self):
        self._session.commit()

    async def rollback(self):
        self._session.rollback()

    async def refresh(self, row):
        self._session.refresh(row)

    async def get(self, model, pk):
        return self._session.get(model, pk)

    @asynccontextmanager
    async def begin_nested(self):
        with self._session.begin_nested():
            yield


def _escalation(**overrides) -> Escalation:
    fields = {
        "id": uuid.uuid4(),
        "organization_id": ORG,
        "project_id": PROJECT,
        "channel": "chat",
        "question": "Do you deliver on Sundays?",
        "contact_email": "pat@example.test",
        "has_contact": True,
        "status": "open",
        "notify_status": "sent",
        "notify_attempts": 1,
        "next_attempt_at": NOW,
        "due_at": NOW + timedelta(hours=24),
        "internal_notes": [],
        "notified_addresses": [],
        "created_at": NOW,
        "updated_at": NOW,
    }
    fields.update(overrides)
    return Escalation(**fields)


def _kb(**overrides) -> KnowledgeBase:
    fields = {
        "id": uuid.uuid4(),
        "organization_id": ORG,
        "project_id": PROJECT,
        "name": "Policies",
        "status": KnowledgeBaseStatus.active,
        "created_at": NOW,
        "updated_at": NOW,
    }
    fields.update(overrides)
    return KnowledgeBase(**fields)


@pytest.fixture(autouse=True)
def _no_storage_or_quota(monkeypatch):
    stored: dict = {}

    def put_object(*, key, body, content_type):
        stored[key] = body.read()
        return f"local://{key}"

    async def no_quota(session, organization_id, incoming_bytes):
        return None

    monkeypatch.setattr(escalation_teach.storage, "put_object", put_object)
    monkeypatch.setattr(
        escalation_teach.quotas, "enforce_document_storage_quota", no_quota
    )
    return stored


@pytest.mark.asyncio
async def test_teach_creates_visitor_questions_base_and_document(_no_storage_or_quota):
    row = _escalation()
    session = _SqliteBackedSession([row])

    outcome = await escalation_teach.teach_from_escalation(
        session, row, answer="Yes, Sunday delivery runs 9am to 1pm.", user_id=USER
    )
    await session.commit()

    assert outcome.created is True
    assert outcome.processing is True
    assert outcome.knowledge_base.name == "Visitor questions"
    assert outcome.knowledge_base.project_id == PROJECT
    assert outcome.knowledge_base.status == KnowledgeBaseStatus.active
    doc = outcome.document
    assert doc.source == "escalation"
    assert doc.external_id == str(row.id)
    assert doc.organization_id == ORG
    assert doc.project_id == PROJECT
    assert doc.status == DocumentStatus.pending
    body = next(iter(_no_storage_or_quota.values())).decode()
    assert "Question: Do you deliver on Sundays?" in body
    assert "Answer: Yes, Sunday delivery runs 9am to 1pm." in body
    # Visitor contact details never enter visitor-facing knowledge.
    assert "pat@example.test" not in body
    assert row.taught_document_id == doc.id
    assert row.taught_by_user_id == USER
    assert row.taught_at is not None
    # Teaching alone does not resolve: this visitor may still need a reply.
    assert row.status == "open"
    # The document.uploaded outbox event carries ids only.
    events = (await session.execute(select(WebhookOutbox))).scalars().all()
    assert len(events) == 1
    assert events[0].payload["source"] == "escalation"
    assert "Sundays" not in str(events[0].payload)


@pytest.mark.asyncio
async def test_teach_prefers_project_base_and_can_resolve():
    org_wide = _kb(name="Org wide", project_id=None, created_at=NOW - timedelta(days=2))
    project_kb = _kb(name="Project policies")
    row = _escalation()
    session = _SqliteBackedSession([org_wide, project_kb, row])

    outcome = await escalation_teach.teach_from_escalation(
        session, row, answer="Yes.", user_id=USER, resolve=True
    )

    assert outcome.knowledge_base.id == project_kb.id
    assert row.status == "resolved"
    assert row.resolved_at is not None


@pytest.mark.asyncio
async def test_teach_repeat_is_idempotent_and_different_answer_conflicts():
    row = _escalation()
    session = _SqliteBackedSession([row])
    first = await escalation_teach.teach_from_escalation(
        session, row, answer="Yes, Sundays too.", user_id=USER
    )
    await session.commit()

    again = await escalation_teach.teach_from_escalation(
        session, row, answer="Yes, Sundays too.", user_id=USER
    )
    assert again.created is False
    assert again.document.id == first.document.id

    with pytest.raises(escalation_teach.TeachConflictError):
        await escalation_teach.teach_from_escalation(
            session, row, answer="No, never on Sundays.", user_id=USER
        )
    docs = (await session.execute(select(Document))).scalars().all()
    assert len(docs) == 1


@pytest.mark.asyncio
async def test_teach_rejects_other_tenant_or_project_base():
    row = _escalation()
    other_tenant = _kb(organization_id=OTHER_ORG)
    other_project = _kb(project_id=OTHER_PROJECT)
    archived = _kb(status=KnowledgeBaseStatus.archived)
    session = _SqliteBackedSession([row, other_tenant, other_project, archived])

    for kb_id in (other_tenant.id, other_project.id, uuid.uuid4()):
        with pytest.raises(escalation_teach.TeachValidationError, match="not found"):
            await escalation_teach.teach_from_escalation(
                session, row, answer="Yes.", user_id=USER, knowledge_base_id=kb_id
            )
    with pytest.raises(escalation_teach.TeachValidationError, match="archived"):
        await escalation_teach.teach_from_escalation(
            session, row, answer="Yes.", user_id=USER, knowledge_base_id=archived.id
        )


@pytest.mark.asyncio
async def test_teach_scrubs_answer_and_validates():
    row = _escalation()
    session = _SqliteBackedSession([row])
    with pytest.raises(escalation_teach.TeachValidationError):
        await escalation_teach.teach_from_escalation(
            session, row, answer="   ", user_id=USER
        )
    with pytest.raises(escalation_teach.TeachValidationError):
        await escalation_teach.teach_from_escalation(
            session, row, answer="x" * 4001, user_id=USER
        )
    body = escalation_teach.taught_body(
        row.question, "Email owner@example.test for Sunday slots."
    ).decode()
    assert "owner@example.test" not in body
    assert "[email]" in body


@pytest.mark.asyncio
async def test_suggested_answer_is_latest_human_reply_never_notes():
    conversation = Conversation(
        id=uuid.uuid4(),
        organization_id=ORG,
        project_id=PROJECT,
        agent_id=uuid.uuid4(),
        channel="chat",
        started_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )
    row = _escalation(
        conversation_id=conversation.id,
        internal_notes=[
            {"at": NOW.isoformat(), "user_id": str(USER), "text": "Internal only."}
        ],
    )
    human = Message(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        sender=MessageSender.agent,
        message="Yes, we deliver on Sundays until 1pm.",
        metadata_={"human": True, "user_id": str(USER)},
        created_at=NOW,
        updated_at=NOW,
    )
    ai = Message(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        sender=MessageSender.agent,
        message="I don't have that information yet.",
        metadata_={"cost_status": "no_model_call"},
        created_at=NOW + timedelta(minutes=5),
        updated_at=NOW,
    )
    session = _SqliteBackedSession([conversation, row, human, ai])

    assert (
        await escalation_teach.suggested_answer(session, row)
        == "Yes, we deliver on Sundays until 1pm."
    )
    # No conversation: no suggestion, never the internal note.
    assert await escalation_teach.suggested_answer(session, _escalation()) is None


@pytest.mark.asyncio
async def test_teach_route_audits_ids_only_and_schedules_processing(monkeypatch):
    from app.api.escalations import routes as teach_routes
    from app.services import audit as audit_module

    # SQLite returns naive datetimes; no due target keeps _to_read
    # from comparing naive against aware (Postgres keeps tzinfo).
    row = _escalation(due_at=None)
    session = _SqliteBackedSession([row])
    scheduled: list = []
    monkeypatch.setattr(
        teach_routes, "process_document", lambda doc_id: scheduled.append(doc_id)
    )
    audit_module._PENDING.clear()

    class _Background:
        def add_task(self, fn, *args):
            fn(*args)

    result = await teach_routes.teach_escalation(
        row.id,
        teach_routes.TeachRequest(answer="Yes, Sunday delivery until 1pm."),
        _Background(),
        ctx=SimpleNamespace(user_id=USER, organization_id=ORG),
        pctx=SimpleNamespace(organization_id=ORG, project_id=PROJECT),
        session=session,
    )

    assert result.created is True
    assert result.knowledge_base_name == "Visitor questions"
    assert result.escalation.taught_document_id == result.document_id
    assert scheduled == [result.document_id]
    records = [r for r in audit_module._PENDING if r["resource"] == "escalation_teach"]
    assert len(records) == 1
    assert records[0]["after"]["document_id"] == str(result.document_id)
    # No question, answer or contact text in the audit record.
    assert "Sundays" not in str(records[0])
    assert "pat@example.test" not in str(records[0])


def test_teach_migration_shape():
    path = BACKEND / "alembic" / "versions" / "20270102_0103_escalation_teach.py"
    spec = importlib.util.spec_from_file_location("migration_0103", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0103_escalation_teach"
    assert module.down_revision == "0102_ai_auxiliary_calls"
    text = path.read_text()
    for column in ("taught_document_id", "taught_at", "taught_by_user_id"):
        assert column in text
    assert "uq_documents_one_taught_per_escalation" in text
    assert "deleted_at IS NULL" in text


@pytest.mark.asyncio
async def test_reteach_retries_failed_processing():
    row = _escalation()
    session = _SqliteBackedSession([row])
    first = await escalation_teach.teach_from_escalation(
        session, row, answer="Yes, Sundays too.", user_id=USER
    )
    await session.commit()
    first.document.status = DocumentStatus.failed
    first.document.processing_error = "boom"
    await session.commit()

    again = await escalation_teach.teach_from_escalation(
        session, row, answer="Yes, Sundays too.", user_id=USER
    )
    assert again.created is False
    assert again.schedule_processing is True
    assert again.document.status == DocumentStatus.pending
    assert again.document.processing_error is None
