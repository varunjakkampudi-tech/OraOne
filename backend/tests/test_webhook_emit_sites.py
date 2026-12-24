"""Emit-site tests for lead / conversation / document webhook events.

Database-free: fake sessions capture ``session.add`` so the real
``webhook_outbox.enqueue`` rows are what is asserted — event name,
organization, payload shape, and (just as important) the paths that must
fire nothing: enriching an existing lead, losing a dedupe race, bulk
imports, re-saving a finished conversation, checksum-duplicate uploads,
and failed document processing.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.api.chat import conversations as conversations_api
from app.api.knowledge import documents as documents_api
from app.api.knowledge import sources as sources_api
from app.database.models.conversation import ConversationChannel, ConversationStatus
from app.database.models.document import Document, DocumentStatus
from app.database.models.lead import Lead, LeadStatus, LeadTemperature
from app.database.models.webhook import WebhookEventType, WebhookOutbox
from app.schemas.chat import ConversationPatch
from app.services import lead_import_service, lead_service
from app.services.document_processing import pipeline

ORG_ID = uuid.uuid4()
NOW = datetime.now(timezone.utc)


class FakeSession:
    """Captures added rows; flush stamps ids/timestamps like the database."""

    def __init__(self, *, scalar=(), get=(), flush_error=None) -> None:
        self.scalar_queue = list(scalar)
        self.get_queue = list(get)
        self.flush_error = flush_error
        self.added: list = []
        self.commits = 0
        self.rollbacks = 0

    def _stamp(self, row) -> None:
        if hasattr(row, "id") and getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        for field in ("created_at", "updated_at"):
            if hasattr(row, field) and getattr(row, field) is None:
                setattr(row, field, NOW)
        # Column defaults a real flush would apply to a Document.
        if isinstance(row, Document):
            if row.version is None:
                row.version = 1
            if row.source is None:
                row.source = "upload"
            if row.suggested_questions is None:
                row.suggested_questions = []
            if row.tags is None:
                row.tags = []
            if row.doc_metadata is None:
                row.doc_metadata = {}

    def add(self, row) -> None:
        self._stamp(row)
        self.added.append(row)

    def add_all(self, rows) -> None:
        for row in rows:
            self.add(row)

    async def flush(self) -> None:
        if self.flush_error is not None:
            error, self.flush_error = self.flush_error, None
            raise error
        for row in self.added:
            self._stamp(row)

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1

    async def refresh(self, row) -> None:
        self._stamp(row)

    async def scalar(self, _stmt):
        return self.scalar_queue.pop(0) if self.scalar_queue else None

    async def get(self, _model, _id):
        return self.get_queue.pop(0) if self.get_queue else None

    async def execute(self, _stmt):
        return SimpleNamespace(rowcount=0)

    @asynccontextmanager
    async def begin_nested(self):
        yield self

    @property
    def outbox(self) -> list[WebhookOutbox]:
        return [row for row in self.added if isinstance(row, WebhookOutbox)]


@pytest.fixture(autouse=True)
def _no_workflow_triggers(monkeypatch):
    async def _noop(_session, _lead):
        return []

    monkeypatch.setattr(lead_service.workflow_triggers, "fire_lead_created", _noop)
    monkeypatch.setattr(
        lead_import_service.workflow_triggers, "fire_lead_created", _noop
    )


def _lead(**over) -> Lead:
    base = dict(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        conversation_id=uuid.uuid4(),
        source="chat",
        status=LeadStatus.new,
        temperature=LeadTemperature.warm,
        score=10,
        extra={},
    )
    base.update(over)
    return Lead(**base)


# ── lead.generated ───────────────────────────────────────────────────────────


async def test_create_lead_enqueues_lead_generated_without_contact_details():
    session = FakeSession()
    lead = await lead_service.create_lead(
        session,
        organization_id=ORG_ID,
        name="A Visitor",
        email="visitor@example.com",
        phone="+919999999999",
        message="Please share pricing",
        source="manual",
    )
    assert len(session.outbox) == 1
    row = session.outbox[0]
    assert row.event == WebhookEventType.LEAD_GENERATED
    assert row.organization_id == ORG_ID
    assert row.payload == {
        "lead_id": str(lead.id),
        "conversation_id": None,
        "source": "manual",
        "status": "new",
    }


async def test_upsert_new_conversation_lead_enqueues_once():
    session = FakeSession(scalar=[None])
    conversation_id = uuid.uuid4()
    lead = await lead_service.upsert_conversation_lead(
        session,
        organization_id=ORG_ID,
        conversation_id=conversation_id,
        email="visitor@example.com",
        source="chat",
    )
    assert len(session.outbox) == 1
    assert session.outbox[0].payload["lead_id"] == str(lead.id)
    assert session.outbox[0].payload["conversation_id"] == str(conversation_id)


async def test_upsert_existing_lead_enriches_without_firing():
    existing = _lead(email=None)
    session = FakeSession(scalar=[existing])
    lead = await lead_service.upsert_conversation_lead(
        session,
        organization_id=ORG_ID,
        conversation_id=existing.conversation_id,
        email="visitor@example.com",
        source="widget",
    )
    assert lead is existing
    assert existing.email == "visitor@example.com"
    assert session.outbox == []


async def test_upsert_losing_dedupe_race_does_not_fire():
    winner = _lead(email=None)
    session = FakeSession(
        scalar=[None, winner],
        flush_error=IntegrityError("insert", {}, Exception("duplicate")),
    )
    lead = await lead_service.upsert_conversation_lead(
        session,
        organization_id=ORG_ID,
        conversation_id=winner.conversation_id,
        email="visitor@example.com",
        source="chat",
    )
    assert lead is winner
    assert session.outbox == []


async def test_bulk_import_does_not_fire_lead_generated():
    parsed = SimpleNamespace(
        rows=[
            SimpleNamespace(
                status=lead_import_service.ROW_VALID,
                row_number=2,
                name="Imported Contact",
                email="imported@example.com",
                phone=None,
                company=None,
                consent="unknown",
                notes=None,
            )
        ]
    )
    session = FakeSession()
    _upload_id, saved = await lead_import_service.save_valid_rows(
        session,
        organization_id=ORG_ID,
        project_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        parsed=parsed,
    )
    assert saved == 1
    assert session.outbox == []


# ── conversation.finished ────────────────────────────────────────────────────


def _conversation(status: ConversationStatus) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        agent_id=uuid.uuid4(),
        channel=ConversationChannel.chat,
        status=status,
        title="Earlier",
        is_pinned=False,
        is_archived=False,
        is_favorite=False,
        tags=[],
        folder_id=None,
    )


async def _patch(monkeypatch, conv, status: str) -> FakeSession:
    session = FakeSession()

    async def _load_thread(_session, _ctx, _conversation_id):
        return conv

    monkeypatch.setattr(conversations_api, "_load_thread", _load_thread)
    monkeypatch.setattr(conversations_api, "_audit", lambda *a, **k: None)
    ctx = SimpleNamespace(organization_id=ORG_ID, user_id=uuid.uuid4())
    await conversations_api.patch_conversation(
        conv.id, ConversationPatch(status=status), ctx=ctx, session=session
    )
    return session


@pytest.mark.parametrize(
    ("before", "after", "fires"),
    [
        (ConversationStatus.active, "completed", True),
        (ConversationStatus.qualified, "completed", True),
        (ConversationStatus.active, "lost", True),
        (ConversationStatus.active, "failed", True),
        (ConversationStatus.completed, "completed", False),
        (ConversationStatus.completed, "failed", False),
        (ConversationStatus.completed, "active", False),
        (ConversationStatus.active, "qualified", False),
        (ConversationStatus.active, "active", False),
    ],
)
async def test_conversation_finished_only_on_terminal_transition(
    monkeypatch, before, after, fires
):
    conv = _conversation(before)
    session = await _patch(monkeypatch, conv, after)
    assert session.commits == 1
    if not fires:
        assert session.outbox == []
        return
    assert len(session.outbox) == 1
    row = session.outbox[0]
    assert row.event == WebhookEventType.CONVERSATION_FINISHED
    assert row.organization_id == ORG_ID
    assert row.payload == {
        "conversation_id": str(conv.id),
        "agent_id": str(conv.agent_id),
        "channel": "chat",
        "status": after,
        "previous_status": before.value,
    }


async def test_reopened_conversation_fires_again_when_finished(monkeypatch):
    conv = _conversation(ConversationStatus.completed)
    assert (await _patch(monkeypatch, conv, "active")).outbox == []
    session = await _patch(monkeypatch, conv, "completed")
    assert len(session.outbox) == 1


# ── document.uploaded ────────────────────────────────────────────────────────


def _patch_upload(monkeypatch, session) -> SimpleNamespace:
    kb = SimpleNamespace(id=uuid.uuid4(), project_id=uuid.uuid4())

    async def _kb_for_org(_session, *, kb_id, organization_id):
        return kb

    async def _read_capped(_file, _cap):
        return b"hello knowledge"

    async def _quota(_session, _org_id, _size):
        return None

    monkeypatch.setattr(documents_api, "_kb_for_org", _kb_for_org)
    monkeypatch.setattr(documents_api, "read_capped", _read_capped)
    monkeypatch.setattr(documents_api, "assert_office_package_safe", lambda *a: None)
    monkeypatch.setattr(documents_api.quotas, "validate_document_type", lambda *a: None)
    monkeypatch.setattr(documents_api.quotas, "enforce_document_storage_quota", _quota)
    monkeypatch.setattr(documents_api.storage, "build_key", lambda **k: "key")
    monkeypatch.setattr(documents_api.storage, "put_object", lambda **k: "stored/key")
    monkeypatch.setattr(documents_api, "audit", lambda *a, **k: None)
    return kb


async def _upload(monkeypatch, session):
    kb = _patch_upload(monkeypatch, session)
    from fastapi import BackgroundTasks

    ctx = SimpleNamespace(organization_id=ORG_ID, user_id=uuid.uuid4())
    file = SimpleNamespace(filename="notes.txt", content_type="text/plain")
    result = await documents_api.upload_document(
        BackgroundTasks(),
        knowledge_base_id=kb.id,
        folder_id=None,
        file=file,
        ctx=ctx,
        session=session,
    )
    return kb, result


async def test_upload_new_document_enqueues_document_uploaded(monkeypatch):
    session = FakeSession(scalar=[None, None])  # no duplicate, no prior version
    kb, _result = await _upload(monkeypatch, session)
    assert session.commits == 1
    assert len(session.outbox) == 1
    row = session.outbox[0]
    doc = next(r for r in session.added if isinstance(r, Document))
    assert row.event == WebhookEventType.DOCUMENT_UPLOADED
    assert row.organization_id == ORG_ID
    assert row.payload == {
        "document_id": str(doc.id),
        "knowledge_base_id": str(kb.id),
        "status": "pending",
        "source": "upload",
        "version": 1,
    }


async def test_upload_duplicate_checksum_fires_nothing(monkeypatch):
    dup = Document(
        id=uuid.uuid4(),
        knowledge_base_id=uuid.uuid4(),
        organization_id=ORG_ID,
        filename="notes.txt",
        storage_key="stored/key",
        status=DocumentStatus.processed,
        source="upload",
        version=1,
        suggested_questions=[],
        tags=[],
        doc_metadata={},
        created_at=NOW,
        updated_at=NOW,
    )
    session = FakeSession(scalar=[dup])

    async def _counts(_session, _doc_id):
        return 3, 3

    monkeypatch.setattr(documents_api, "_chunk_counts_for_doc", _counts)
    await _upload(monkeypatch, session)
    assert session.outbox == []
    assert session.commits == 0


async def test_upload_new_version_enqueues_document_uploaded(monkeypatch):
    existing = Document(
        id=uuid.uuid4(),
        knowledge_base_id=uuid.uuid4(),
        organization_id=ORG_ID,
        filename="notes.txt",
        storage_key="stored/old",
        checksum="old",
        file_size=3,
        status=DocumentStatus.processed,
        source="upload",
        version=2,
        suggested_questions=[],
        tags=[],
        doc_metadata={},
        created_at=NOW,
        updated_at=NOW,
    )
    session = FakeSession(scalar=[None, existing])
    await _upload(monkeypatch, session)
    assert existing.version == 3
    assert len(session.outbox) == 1
    assert session.outbox[0].event == WebhookEventType.DOCUMENT_UPLOADED
    assert session.outbox[0].payload["document_id"] == str(existing.id)
    assert session.outbox[0].payload["version"] == 3


async def test_ingest_text_source_enqueues_document_uploaded(monkeypatch):
    kb = SimpleNamespace(id=uuid.uuid4(), project_id=uuid.uuid4())
    session = FakeSession(scalar=[None])

    async def _quota(_session, _org_id, _size):
        return None

    monkeypatch.setattr(sources_api.quotas, "validate_document_type", lambda *a: None)
    monkeypatch.setattr(sources_api.quotas, "enforce_document_storage_quota", _quota)
    monkeypatch.setattr(sources_api.storage, "build_key", lambda **k: "key")
    monkeypatch.setattr(sources_api.storage, "put_object", lambda **k: "stored/key")
    monkeypatch.setattr(sources_api, "audit", lambda *a, **k: None)

    from fastapi import BackgroundTasks

    await sources_api._ingest(
        session,
        BackgroundTasks(),
        kb=kb,
        organization_id=ORG_ID,
        user_id=uuid.uuid4(),
        filename="note.txt",
        content_type="text/plain",
        body=b"# Note\n\nhello",
        folder_id=None,
        source="text",
        source_ref="Note",
    )
    assert len(session.outbox) == 1
    row = session.outbox[0]
    assert row.event == WebhookEventType.DOCUMENT_UPLOADED
    assert row.payload["source"] == "text"
    assert row.payload["knowledge_base_id"] == str(kb.id)
    assert "source_ref" not in row.payload


# ── document.processed ───────────────────────────────────────────────────────


def _document(**over) -> SimpleNamespace:
    base = dict(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        project_id=uuid.uuid4(),
        knowledge_base_id=uuid.uuid4(),
        filename="notes.txt",
        file_type="text/plain",
        storage_key="stored/key",
        status=DocumentStatus.pending,
        source="upload",
        deleted_at=None,
        checksum=None,
        summary=None,
        suggested_questions=[],
        doc_metadata={},
        processing_started_at=None,
        processing_completed_at=None,
        processing_error=None,
    )
    base.update(over)
    return SimpleNamespace(**base)


async def test_processing_success_enqueues_document_processed(monkeypatch, tmp_path):
    stored = tmp_path / "notes.txt"
    stored.write_text("Pricing and delivery details for customers.", encoding="utf-8")
    doc = _document()
    session = FakeSession(get=[doc])
    monkeypatch.setattr(pipeline.storage, "local_path", lambda _key: stored)
    monkeypatch.setattr(
        pipeline, "get_embedding_provider", lambda: SimpleNamespace(name="hash")
    )
    monkeypatch.setattr(pipeline, "_embed_chunks", lambda texts: [None] * len(texts))

    await pipeline._run_pipeline(session, doc.id)

    assert doc.status is DocumentStatus.processed
    assert len(session.outbox) == 1
    row = session.outbox[0]
    assert row.event == WebhookEventType.DOCUMENT_PROCESSED
    assert row.organization_id == ORG_ID
    assert row.payload["document_id"] == str(doc.id)
    assert row.payload["status"] == "processed"
    assert row.payload["source"] == "upload"
    assert row.payload["chunk_count"] >= 1


async def test_processing_failure_fires_nothing(monkeypatch, tmp_path):
    stored = tmp_path / "notes.txt"
    stored.write_text("hello", encoding="utf-8")
    doc = _document()
    fresh = _document(id=doc.id)
    session = FakeSession(get=[doc, fresh])
    monkeypatch.setattr(pipeline.storage, "local_path", lambda _key: stored)

    def _boom(*_args):
        raise ValueError("cannot parse")

    monkeypatch.setattr(pipeline, "extract_text", _boom)

    await pipeline._run_pipeline(session, doc.id)

    assert fresh.status is DocumentStatus.failed
    assert session.outbox == []
