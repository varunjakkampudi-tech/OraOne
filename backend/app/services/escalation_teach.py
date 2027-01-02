"""Teach from an escalation: turn an unanswered question into knowledge.

One action in the escalation queue takes the visitor's (already
scrubbed) question plus the team's answer and ingests it as a
question/answer document through the exact pipeline file upload and
text sources use: a ``documents`` row in a knowledge base, stored via
:mod:`app.services.storage`, then chunked and embedded by
``process_document`` (scheduled by the route as a background task).
The assistant can then answer the same question from that passage.

Tenant and project scope are enforced here, not trusted from the
caller: the escalation row carries organization and project, a chosen
knowledge base must belong to that organization and to that project
(or be organization-wide), and the document is stamped with the
escalation's organization and project so retrieval stays confined to
that project. With no knowledge base chosen, the earliest active one
for the project (then organization-wide) is used, or a
"Visitor questions" base is created for the project — that is what
makes the action one tap.

Idempotent: teaching the same escalation the same answer again
returns the existing document. Teaching a different answer after one
was taught is a conflict — the taught document is edited in Knowledge
instead, so the queue never silently diverges from what the assistant
reads. The partial unique index
``uq_documents_one_taught_per_escalation`` makes concurrent teaches
produce exactly one live document.

The answer is scrubbed the same way the question was (emails,
credentials and URL query strings removed) because it becomes
visitor-facing knowledge. Contact details from the escalation are
never copied into the document.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.log_redaction import scrub_text
from app.database.models.conversation import Conversation
from app.database.models.document import Document, DocumentStatus
from app.database.models.escalation import Escalation, EscalationStatus
from app.database.models.knowledge_base import KnowledgeBase, KnowledgeBaseStatus
from app.database.models.message import Message, MessageSender
from app.database.models.webhook import WebhookEventType
from app.services import quotas, storage, webhook_outbox
from app.services.document_processing import compute_checksum

ANSWER_CHARS = 4000
DEFAULT_KB_NAME = "Visitor questions"


class TeachValidationError(ValueError):
    """The answer or chosen knowledge base cannot be taught."""


class TeachConflictError(ValueError):
    """This escalation was already taught a different answer."""


@dataclass
class TeachOutcome:
    document: Document
    knowledge_base: KnowledgeBase
    #: False when an existing taught/duplicate document was returned.
    created: bool
    #: True when the document is still awaiting chunking/embedding.
    processing: bool
    #: True when the route should schedule document processing: a new
    #: document, or an existing one whose processing had failed.
    schedule_processing: bool = False


def taught_body(question: str, answer: str) -> bytes:
    """The ingested Q&A document body (question already scrubbed)."""
    clean_answer = scrub_text((answer or "").strip(), limit=ANSWER_CHARS)
    title = (question or "").strip()[:160] or "Visitor question"
    return (
        f"# {title}\n\nQuestion: {(question or '').strip()}\n\nAnswer: {clean_answer}\n"
    ).encode("utf-8")


async def eligible_knowledge_bases(
    session: AsyncSession, escalation: Escalation
) -> list[KnowledgeBase]:
    """Knowledge bases this escalation may be taught into.

    Same organization, project-scoped to the escalation's project or
    organization-wide, not archived, not deleted. Project bases first.
    """
    rows = await session.execute(
        select(KnowledgeBase)
        .where(KnowledgeBase.organization_id == escalation.organization_id)
        .where(
            (KnowledgeBase.project_id == escalation.project_id)
            | (KnowledgeBase.project_id.is_(None))
        )
        .where(KnowledgeBase.status != KnowledgeBaseStatus.archived)
        .where(KnowledgeBase.deleted_at.is_(None))
        .order_by(KnowledgeBase.created_at.asc())
    )
    bases = list(rows.scalars().all())
    bases.sort(key=lambda kb: 0 if kb.project_id == escalation.project_id else 1)
    return bases


async def _resolve_knowledge_base(
    session: AsyncSession,
    escalation: Escalation,
    knowledge_base_id: Optional[uuid.UUID],
) -> KnowledgeBase:
    if knowledge_base_id is not None:
        kb = await session.scalar(
            select(KnowledgeBase)
            .where(KnowledgeBase.id == knowledge_base_id)
            .where(KnowledgeBase.organization_id == escalation.organization_id)
            .where(
                (KnowledgeBase.project_id == escalation.project_id)
                | (KnowledgeBase.project_id.is_(None))
            )
            .where(KnowledgeBase.deleted_at.is_(None))
        )
        if kb is None:
            # Another tenant's (or another project's) base is
            # indistinguishable from a missing one.
            raise TeachValidationError("Knowledge base not found.")
        if kb.status == KnowledgeBaseStatus.archived:
            raise TeachValidationError(
                "That knowledge base is archived. Choose an active one."
            )
        return kb
    bases = await eligible_knowledge_bases(session, escalation)
    active = [kb for kb in bases if kb.status == KnowledgeBaseStatus.active]
    if active:
        return active[0]
    if bases:
        return bases[0]
    kb = KnowledgeBase(
        organization_id=escalation.organization_id,
        project_id=escalation.project_id,
        name=DEFAULT_KB_NAME,
        description=(
            "Answers taught from visitor questions the assistant could not answer."
        ),
        status=KnowledgeBaseStatus.active,
    )
    session.add(kb)
    await session.flush()
    return kb


async def _live_taught_document(
    session: AsyncSession, escalation: Escalation
) -> Optional[Document]:
    """The live document already taught from this escalation, if any."""
    return await session.scalar(
        select(Document)
        .where(Document.source == "escalation")
        .where(Document.external_id == str(escalation.id))
        .where(Document.organization_id == escalation.organization_id)
        .where(Document.deleted_at.is_(None))
    )


async def suggested_answer(
    session: AsyncSession, escalation: Escalation
) -> Optional[str]:
    """The team's latest human reply in the conversation, if there is one.

    A human reply was already sent to the visitor, so it is a safe
    prefill for the answer. Internal notes are never suggested: they
    are team-only and were not written for visitors. Scoped through
    the conversation's organization and project.
    """
    if escalation.conversation_id is None:
        return None
    message = await session.scalar(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.conversation_id == escalation.conversation_id)
        .where(Conversation.organization_id == escalation.organization_id)
        .where(Conversation.project_id == escalation.project_id)
        .where(Message.sender == MessageSender.agent)
        .where(Message.metadata_["human"].as_boolean().is_(True))
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    if message is None:
        return None
    text = (message.message or "").strip()
    return text[:ANSWER_CHARS] or None


async def teach_from_escalation(
    session: AsyncSession,
    escalation: Escalation,
    *,
    answer: str,
    user_id: uuid.UUID,
    knowledge_base_id: Optional[uuid.UUID] = None,
    resolve: bool = False,
) -> TeachOutcome:
    """Ingest the Q&A document and link it to the escalation.

    Flushes but never commits; the route commits, audit-logs and
    schedules document processing. Raises TeachValidationError /
    TeachConflictError for caller mistakes.
    """
    clean_answer = (answer or "").strip()
    if not clean_answer:
        raise TeachValidationError("Write the answer the assistant should give.")
    if len(clean_answer) > ANSWER_CHARS:
        raise TeachValidationError(
            f"The answer is too long (at most {ANSWER_CHARS} characters)."
        )
    body = taught_body(escalation.question, clean_answer)
    checksum = compute_checksum(body)

    existing = await _live_taught_document(session, escalation)
    if existing is not None:
        if existing.checksum != checksum:
            raise TeachConflictError(
                "This question was already taught a different answer. "
                "Edit the taught document in Knowledge instead."
            )
        kb = await session.get(KnowledgeBase, existing.knowledge_base_id)
        if kb is None:  # pragma: no cover - FK guarantees the base
            raise TeachValidationError("Knowledge base not found.")
        _link(escalation, existing, user_id=user_id, resolve=resolve)
        retry = existing.status == DocumentStatus.failed
        if retry:
            existing.status = DocumentStatus.pending
            existing.processing_error = None
        await session.flush()
        return TeachOutcome(
            document=existing,
            knowledge_base=kb,
            created=False,
            processing=existing.status
            in (DocumentStatus.pending, DocumentStatus.processing),
            schedule_processing=retry,
        )

    kb = await _resolve_knowledge_base(session, escalation, knowledge_base_id)

    # Identical content already in the chosen base: link to it rather
    # than storing a second copy (same rule as text/website ingest).
    duplicate = await session.scalar(
        select(Document)
        .where(Document.knowledge_base_id == kb.id)
        .where(Document.checksum == checksum)
        .where(Document.deleted_at.is_(None))
    )
    if duplicate is not None:
        _link(escalation, duplicate, user_id=user_id, resolve=resolve)
        retry = duplicate.status == DocumentStatus.failed
        if retry:
            duplicate.status = DocumentStatus.pending
            duplicate.processing_error = None
        await session.flush()
        return TeachOutcome(
            document=duplicate,
            knowledge_base=kb,
            created=False,
            processing=duplicate.status
            in (DocumentStatus.pending, DocumentStatus.processing),
            schedule_processing=retry,
        )

    filename = f"visitor-question-{escalation.id.hex[:8]}.txt"
    quotas.validate_document_type(filename, "text/plain", body)
    await quotas.enforce_document_storage_quota(
        session, escalation.organization_id, len(body)
    )
    key = storage.build_key(
        organization_id=str(escalation.organization_id),
        knowledge_base_id=str(kb.id),
        filename=filename,
    )
    storage_key = storage.put_object(
        key=key, body=BytesIO(body), content_type="text/plain"
    )
    document = Document(
        knowledge_base_id=kb.id,
        organization_id=escalation.organization_id,
        project_id=escalation.project_id,
        filename=filename,
        file_type="text/plain",
        file_size=len(body),
        storage_key=storage_key,
        checksum=checksum,
        status=DocumentStatus.pending,
        source="escalation",
        external_id=str(escalation.id),
        doc_metadata={"escalation_id": str(escalation.id)},
    )
    try:
        # The savepoint keeps a lost concurrent-teach race from
        # aborting the caller's transaction; the unique index
        # guarantees exactly one live taught document.
        async with session.begin_nested():
            session.add(document)
            await session.flush()
    except IntegrityError:
        winner = await _live_taught_document(session, escalation)
        if winner is None:
            raise
        if winner.checksum != checksum:
            raise TeachConflictError(
                "This question was already taught a different answer. "
                "Edit the taught document in Knowledge instead."
            ) from None
        winner_kb = await session.get(KnowledgeBase, winner.knowledge_base_id)
        if winner_kb is None:  # pragma: no cover - FK guarantees the base
            raise TeachValidationError("Knowledge base not found.") from None
        _link(escalation, winner, user_id=user_id, resolve=resolve)
        await session.flush()
        return TeachOutcome(
            document=winner,
            knowledge_base=winner_kb,
            created=False,
            processing=winner.status
            in (DocumentStatus.pending, DocumentStatus.processing),
        )

    # Same document.uploaded event as an upload, tagged with the
    # escalation source. Ids and status only — never the question,
    # answer or visitor contact details.
    webhook_outbox.enqueue(
        session,
        organization_id=escalation.organization_id,
        event=WebhookEventType.DOCUMENT_UPLOADED,
        data={
            "document_id": str(document.id),
            "knowledge_base_id": str(kb.id),
            "status": DocumentStatus.pending.value,
            "source": "escalation",
            "version": document.version,
        },
    )
    _link(escalation, document, user_id=user_id, resolve=resolve)
    await session.flush()
    return TeachOutcome(
        document=document,
        knowledge_base=kb,
        created=True,
        processing=True,
        schedule_processing=True,
    )


def _link(
    escalation: Escalation,
    document: Document,
    *,
    user_id: uuid.UUID,
    resolve: bool,
) -> None:
    escalation.taught_document_id = document.id
    escalation.taught_at = datetime.now(timezone.utc)
    escalation.taught_by_user_id = user_id
    if resolve and escalation.status != EscalationStatus.resolved:
        escalation.status = EscalationStatus.resolved
        escalation.resolved_at = datetime.now(timezone.utc)
