"""Document processing: embedding and pipeline orchestration."""

from __future__ import annotations

import asyncio
import uuid
from datetime import (
    datetime,
    timezone,
)
from typing import Optional
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.document import (
    Document,
    DocumentStatus,
)
from app.database.models.document_chunk import DocumentChunk
from app.database.models.webhook import WebhookEventType
from app.database.session import (
    AsyncSessionLocal,
    init_engine,
)
from app.providers.embeddings import get_embedding_provider
from app.services import storage, webhook_outbox
from app.database.rls import service_session

from app.services.document_processing.extraction import (
    log,
    extract_text,
)
from app.services.document_processing.chunking import chunk_pages
from app.services.document_processing.text_analysis import (
    _WORD_RE,
    compute_checksum,
    summarize_text,
    derive_questions,
)


def _embed_chunks(texts: list[str]) -> list[Optional[list[float]]]:
    """Embed chunk texts, returning one vector per text (or ``None`` on
    failure so the chunk is still persisted without an embedding).

    Embedding is a best-effort enrichment: a provider outage degrades
    retrieval to the keyword fallback rather than failing the whole
    document.
    """
    if not texts:
        return []
    provider = get_embedding_provider()
    try:
        vectors: list[Optional[list[float]]] = list(provider.embed(texts))
        if len(vectors) != len(texts):
            # A short/long provider response would silently drop or
            # misalign chunks at the zip() call sites; degrade to
            # no-vector chunks instead of losing content.
            log.warning(
                "embed_chunks returned %d vectors for %d texts; "
                "storing chunks without vectors.",
                len(vectors),
                len(texts),
            )
            return [None] * len(texts)
        return vectors
    except Exception as e:  # noqa: BLE001 — degrade, don't fail the pipeline
        log.warning("embed_chunks failed (%s); storing chunks without vectors.", e)
        return [None] * len(texts)


async def process_document(document_id: uuid.UUID) -> None:
    """Run the full pipeline for one document, in its own session.

    Designed to be called from ``BackgroundTasks`` *after* the request
    that uploaded the document returns. Owns its own ``AsyncSession``
    so the original request session can close cleanly.

    Always-on guarantees:
      * Sets ``status='processing'`` + ``processing_started_at`` when work begins.
      * On success → ``status='processed'`` + ``processing_completed_at`` + chunk rows.
      * On any exception → ``status='failed'`` + ``processing_error`` populated.
    """
    if AsyncSessionLocal is None:
        init_engine()
    from app.database.session import AsyncSessionLocal as Maker

    async with service_session(Maker, reason="document_processing") as session:
        await _run_pipeline(session, document_id)


async def _run_pipeline(session: AsyncSession, document_id: uuid.UUID) -> None:
    doc = await session.get(Document, document_id)
    if doc is None or doc.deleted_at is not None:
        log.warning("doc_process_skip missing_or_deleted document_id=%s", document_id)
        return

    # Status → processing
    doc.status = DocumentStatus.processing
    doc.processing_started_at = datetime.now(timezone.utc)
    doc.processing_error = None
    await session.commit()

    try:
        # Read bytes from storage
        data = storage.local_path(doc.storage_key).read_bytes()

        pages = extract_text(doc.filename, doc.file_type, data)
        chunks = chunk_pages(pages, source_file=doc.filename)

        # R2 enrichment — always-on, deterministic so it can't fail the run.
        full_text = "\n\n".join(p.text for p in pages if p.text)
        try:
            doc.checksum = compute_checksum(data)
            doc.summary = summarize_text(full_text)
            doc.suggested_questions = derive_questions(full_text, pages)
            word_count = len(_WORD_RE.findall(full_text))
            doc.doc_metadata = {
                **(doc.doc_metadata or {}),
                "pages": len(pages),
                "word_count": word_count,
                "char_count": len(full_text),
                "chunk_count": len(chunks),
            }
        except Exception as e:  # noqa: BLE001 — enrichment is best-effort
            log.warning("doc_enrich_failed doc=%s err=%s", doc.id, e)

        # Phase 9: embed every chunk. Failure to embed must not lose the
        # chunks — we degrade to NULL embeddings (chunk still searchable
        # by the keyword fallback) and log it. Paid (OpenRouter) embedding
        # is reserved against the org's token/USD caps first; exhaustion
        # stores chunks without vectors instead of spending uncounted.
        chunk_texts = [c.content for c in chunks]
        embeddings: list[Optional[list[float]]] = [None] * len(chunk_texts)
        provider = get_embedding_provider()
        if getattr(provider, "name", "") == "hash" or not chunk_texts:
            # Embedding may call a provider over HTTP; never block the loop.
            embeddings = await asyncio.to_thread(_embed_chunks, chunk_texts)
        else:
            from app.services import usage_service

            reservation = await usage_service.reserve_ai_call(
                session,
                doc.organization_id,
                model=getattr(provider, "model", "embedding"),
                prompt_tokens=max(1, sum(len(t) for t in chunk_texts) // 4),
                max_output_tokens=0,
                count_message=False,
                purpose="document_embedding",
            )
            if reservation is None:
                log.warning("embed skipped doc=%s: AI allowance exhausted", doc.id)
            else:
                embeddings = await asyncio.to_thread(_embed_chunks, chunk_texts)
                await usage_service.settle_ai_call(
                    session,
                    reservation,
                    actual_tokens=reservation.token_estimate,
                )

        # Clear any prior chunks (reprocess path) then bulk-insert new ones.
        await session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == doc.id)
        )
        for c, emb in zip(chunks, embeddings):
            session.add(
                DocumentChunk(
                    document_id=doc.id,
                    organization_id=doc.organization_id,
                    project_id=doc.project_id,
                    knowledge_base_id=doc.knowledge_base_id,
                    chunk_index=c.index,
                    content=c.content,
                    chunk_metadata=c.metadata,
                    embedding=emb,
                )
            )

        doc.status = DocumentStatus.processed
        doc.processing_completed_at = datetime.now(timezone.utc)
        # Queue document.processed in this session so it commits (or
        # rolls back) together with the processed status and chunks.
        # Fires on every successful (re)processing; failures fire nothing.
        webhook_outbox.enqueue(
            session,
            organization_id=doc.organization_id,
            event=WebhookEventType.DOCUMENT_PROCESSED,
            data={
                "document_id": str(doc.id) if doc.id is not None else None,
                "knowledge_base_id": (
                    str(doc.knowledge_base_id)
                    if doc.knowledge_base_id is not None
                    else None
                ),
                "status": DocumentStatus.processed.value,
                "source": doc.source,
                "chunk_count": len(chunks),
            },
        )
        await session.commit()

        embedded = sum(1 for e in embeddings if e is not None)
        log.info(
            "doc_process_ok doc=%s chunks=%d embedded=%d ms=%d",
            doc.id,
            len(chunks),
            embedded,
            int(
                (
                    doc.processing_completed_at - doc.processing_started_at
                ).total_seconds()
                * 1000
            ),
        )
    except Exception as e:  # noqa: BLE001 — we want to capture *any* failure
        log.exception("doc_process_failed doc=%s err=%s", doc.id, e)
        # Re-fetch after rollback to keep the row writable.
        await session.rollback()
        fresh = await session.get(Document, document_id)
        if fresh is not None:
            fresh.status = DocumentStatus.failed
            fresh.processing_completed_at = datetime.now(timezone.utc)
            fresh.processing_error = f"{type(e).__name__}: {e}"[:1000]
            await session.commit()
