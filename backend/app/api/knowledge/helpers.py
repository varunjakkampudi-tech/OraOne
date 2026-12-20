"""Knowledge API shared helpers (split from routes.py)."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import (
    HTTPException,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.document import Document
from app.database.models.document_chunk import DocumentChunk
from app.database.models.knowledge_base import KnowledgeBase
from app.schemas.knowledge import (
    DocumentRead,
)


def _doc_to_read(
    doc: Document, *, chunk_count: int, embedded_count: int = 0
) -> DocumentRead:
    """Compose the DocumentRead payload, deriving ``processing_time_ms``."""
    elapsed_ms = None
    if doc.processing_started_at and doc.processing_completed_at:
        elapsed_ms = int(
            (doc.processing_completed_at - doc.processing_started_at).total_seconds()
            * 1000
        )
    return DocumentRead.model_validate(
        {
            **doc.__dict__,
            "chunk_count": chunk_count,
            "embedded_count": embedded_count,
            "processing_time_ms": elapsed_ms,
        }
    )


# ─────────────────── helpers ───────────────────


def _parse_enum(enum_cls, value, *, field: str):
    try:
        return enum_cls(value)
    except ValueError as e:
        valid = ", ".join(repr(m.value) for m in enum_cls)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid {field} {value!r}. Allowed: {valid}.",
        ) from e


async def _kb_for_org(
    session: AsyncSession, *, kb_id: uuid.UUID, organization_id: uuid.UUID
) -> Optional[KnowledgeBase]:
    return await session.scalar(
        select(KnowledgeBase)
        .where(KnowledgeBase.id == kb_id)
        .where(KnowledgeBase.organization_id == organization_id)
        .where(KnowledgeBase.deleted_at.is_(None))
    )


async def _doc_for_org(
    session: AsyncSession, *, doc_id: uuid.UUID, organization_id: uuid.UUID
) -> Optional[Document]:
    return await session.scalar(
        select(Document)
        .where(Document.id == doc_id)
        .where(Document.organization_id == organization_id)
        .where(Document.deleted_at.is_(None))
    )


async def _doc_count_for_kb(session: AsyncSession, kb_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count(Document.id))
            .where(Document.knowledge_base_id == kb_id)
            .where(Document.deleted_at.is_(None))
        )
        or 0
    )


async def _chunk_count_for_doc(session: AsyncSession, doc_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_id == doc_id
            )
        )
        or 0
    )


async def _chunk_counts_for_doc(
    session: AsyncSession, doc_id: uuid.UUID
) -> tuple[int, int]:
    """Return ``(total_chunks, embedded_chunks)`` for a document, where
    embedded chunks are those that carry a non-null vector."""
    total = await _chunk_count_for_doc(session, doc_id)
    embedded = int(
        await session.scalar(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_id == doc_id,
                DocumentChunk.embedding.isnot(None),
            )
        )
        or 0
    )
    return total, embedded
