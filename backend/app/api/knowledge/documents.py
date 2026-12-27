"""Document upload/list/process/stats endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.document import Document, DocumentStatus
from app.database.models.document_chunk import DocumentChunk
from app.database.models.document_version import DocumentVersion
from app.database.models.knowledge_base import KnowledgeBase
from app.database.models.knowledge_folder import KnowledgeFolder
from app.database.models.webhook import WebhookEventType
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_role,
)
from app.core.permissions import Permission
from app.middleware.org_context import require_permission
from app.schemas.knowledge import (
    ChunkRead,
    DocumentListResponse,
    DocumentRead,
    KnowledgeStats,
)
from app.services import quotas, storage, webhook_outbox
from app.services.search_terms import ilike
from app.services.upload_limits import assert_office_package_safe, read_capped
from app.services.audit import audit
from app.services.document_processing import compute_checksum, process_document

from app.api.knowledge.helpers import (
    _chunk_count_for_doc,
    _chunk_counts_for_doc,
    _doc_for_org,
    _doc_to_read,
    _kb_for_org,
    _parse_enum,
)

router = APIRouter(tags=["knowledge"])

# ─────────────────── Documents ───────────────────

# Size cap for the upload path. Keep it small enough to be a sane
# default; ops can bump via env later if needed.
_DEFAULT_MAX_BYTES = 25 * 1024 * 1024  # 25 MiB


@router.post(
    "/api/documents/upload",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document into a knowledge base",
    description=(
        "Multipart upload. Required form fields: "
        "`knowledge_base_id` (UUID) and `file` (the binary). "
        "The file body is written to the local upload directory. A `documents` row is "
        "created in `pending` status — chunking + embedding happen in a "
        "later phase."
    ),
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def upload_document(
    background_tasks: BackgroundTasks,
    knowledge_base_id: uuid.UUID = Form(..., description="Target knowledge base UUID."),
    folder_id: Optional[uuid.UUID] = Form(
        default=None, description="Optional target folder UUID."
    ),
    file: UploadFile = File(..., description="Source file (PDF, TXT, DOCX, etc.)."),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> DocumentRead:
    kb = await _kb_for_org(
        session, kb_id=knowledge_base_id, organization_id=ctx.organization_id
    )
    if kb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found."
        )

    # Validate folder (if any) belongs to this KB + org.
    if folder_id is not None:
        folder = await session.scalar(
            select(KnowledgeFolder)
            .where(KnowledgeFolder.id == folder_id)
            .where(KnowledgeFolder.knowledge_base_id == kb.id)
            .where(KnowledgeFolder.organization_id == ctx.organization_id)
        )
        if folder is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Folder not found."
            )

    filename = file.filename or "upload.bin"
    # Chunked read that stops at the cap: an oversized body is never buffered whole.
    body = await read_capped(file, _DEFAULT_MAX_BYTES)
    # Extension/content allowlist: only types the pipeline can parse.
    quotas.validate_document_type(filename, file.content_type, body)
    # OOXML packages (.docx/.xlsx/.xlsm/.pptx) are zip archives: refuse zip bombs.
    assert_office_package_safe(filename, body)

    from io import BytesIO

    checksum = compute_checksum(body)

    # ── Duplicate / version detection ──
    # Identical bytes already present in this KB → dedup (return existing).
    dup = await session.scalar(
        select(Document)
        .where(Document.knowledge_base_id == kb.id)
        .where(Document.checksum == checksum)
        .where(Document.deleted_at.is_(None))
    )
    if dup is not None:
        total_c, embedded_c = await _chunk_counts_for_doc(session, dup.id)
        audit(
            "duplicate_skipped",
            resource="document",
            resource_id=str(dup.id),
            organization_id=str(ctx.organization_id),
            user_id=str(ctx.user_id),
            meta={"filename": filename, "checksum": checksum},
        )
        return _doc_to_read(dup, chunk_count=total_c, embedded_count=embedded_c)

    # Same filename, different content → new version of the existing doc.
    existing = await session.scalar(
        select(Document)
        .where(Document.knowledge_base_id == kb.id)
        .where(Document.filename == filename)
        .where(Document.deleted_at.is_(None))
    )

    # Per-org storage quota, checked before any bytes are stored. A new
    # version keeps the old file, so the full incoming size counts.
    await quotas.enforce_document_storage_quota(session, ctx.organization_id, len(body))

    key = storage.build_key(
        organization_id=str(ctx.organization_id),
        knowledge_base_id=str(kb.id),
        filename=filename,
    )
    storage_key = storage.put_object(
        key=key, body=BytesIO(body), content_type=file.content_type
    )

    if existing is not None:
        # Snapshot the prior file as a version row, then replace in place.
        session.add(
            DocumentVersion(
                document_id=existing.id,
                organization_id=ctx.organization_id,
                version=existing.version,
                storage_key=existing.storage_key,
                checksum=existing.checksum,
                file_size=existing.file_size,
                filename=existing.filename,
            )
        )
        existing.storage_key = storage_key
        existing.file_size = len(body)
        existing.file_type = file.content_type
        existing.checksum = checksum
        existing.version = (existing.version or 1) + 1
        existing.status = DocumentStatus.pending
        existing.processing_error = None
        if folder_id is not None:
            existing.folder_id = folder_id
        # New content for an existing document is still an upload; queue
        # the event in the same transaction as the version bump. A
        # byte-identical duplicate (handled above) fires nothing.
        webhook_outbox.enqueue(
            session,
            organization_id=ctx.organization_id,
            event=WebhookEventType.DOCUMENT_UPLOADED,
            data={
                "document_id": str(existing.id),
                "knowledge_base_id": str(existing.knowledge_base_id),
                "status": DocumentStatus.pending.value,
                "source": existing.source,
                "version": existing.version,
            },
        )
        await session.commit()
        await session.refresh(existing)
        audit(
            "version_added",
            resource="document",
            resource_id=str(existing.id),
            organization_id=str(ctx.organization_id),
            user_id=str(ctx.user_id),
            after={"filename": existing.filename, "version": existing.version},
        )
        background_tasks.add_task(process_document, existing.id)
        return _doc_to_read(existing, chunk_count=0)

    doc = Document(
        knowledge_base_id=kb.id,
        organization_id=ctx.organization_id,
        project_id=kb.project_id,
        filename=filename,
        file_type=file.content_type,
        file_size=len(body),
        storage_key=storage_key,
        checksum=checksum,
        folder_id=folder_id,
        status=DocumentStatus.pending,
    )
    session.add(doc)
    await session.flush()
    webhook_outbox.enqueue(
        session,
        organization_id=ctx.organization_id,
        event=WebhookEventType.DOCUMENT_UPLOADED,
        data={
            "document_id": str(doc.id) if doc.id is not None else None,
            "knowledge_base_id": str(doc.knowledge_base_id),
            "status": DocumentStatus.pending.value,
            "source": doc.source,
            "version": doc.version,
        },
    )
    await session.commit()
    await session.refresh(doc)

    audit(
        "create",
        resource="document",
        resource_id=str(doc.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after={
            "filename": doc.filename,
            "file_size": doc.file_size,
            "file_type": doc.file_type,
            "knowledge_base_id": str(doc.knowledge_base_id),
        },
    )

    # Phase 7: kick off processing in the background. The HTTP response
    # returns immediately while the worker chunks the file. Subsequent
    # polls of /api/documents/{id} or /api/documents/{id}/chunks show
    # the live status transition pending → processing → processed.
    background_tasks.add_task(process_document, doc.id)

    return _doc_to_read(doc, chunk_count=0)


@router.get(
    "/api/documents",
    response_model=DocumentListResponse,
    summary="List documents",
    description="Paginated. Filter by `knowledge_base_id`, `status`, or free-text `q` on filename.",
)
async def list_documents(
    knowledge_base_id: Optional[uuid.UUID] = Query(default=None),
    status_: Optional[str] = Query(default=None, alias="status"),
    q: Optional[str] = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> DocumentListResponse:
    filters = [
        Document.organization_id == ctx.organization_id,
        Document.deleted_at.is_(None),
    ]
    if knowledge_base_id is not None:
        filters.append(Document.knowledge_base_id == knowledge_base_id)
    if status_:
        filters.append(
            Document.status == _parse_enum(DocumentStatus, status_, field="status")
        )
    if q and q.strip():
        filters.append(ilike(Document.filename, q))

    total = int(
        await session.scalar(select(func.count(Document.id)).where(*filters)) or 0
    )

    rows = (
        await session.scalars(
            select(Document)
            .where(*filters)
            .order_by(desc(Document.created_at), desc(Document.id))
            .limit(limit)
            .offset(offset)
        )
    ).all()

    items: list[DocumentRead] = []
    for d in rows:
        total_c, embedded_c = await _chunk_counts_for_doc(session, d.id)
        items.append(_doc_to_read(d, chunk_count=total_c, embedded_count=embedded_c))

    return DocumentListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/api/documents/{document_id}",
    response_model=DocumentRead,
    summary="Get one document",
)
async def get_document(
    document_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> DocumentRead:
    doc = await _doc_for_org(
        session, doc_id=document_id, organization_id=ctx.organization_id
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found."
        )
    total_c, embedded_c = await _chunk_counts_for_doc(session, doc.id)
    return _doc_to_read(doc, chunk_count=total_c, embedded_count=embedded_c)


@router.post(
    "/api/documents/{document_id}/process",
    response_model=DocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="(Re)trigger processing for a document",
    description=(
        "Kicks off the extract → normalise → chunk pipeline in the "
        "background. The response is the current document state with "
        "`status='processing'`; poll `GET /api/documents/{id}` or "
        "`/chunks` for progress. Reprocessing wipes any existing chunks "
        "for this document and rebuilds them from the source file."
    ),
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def process_document_endpoint(
    document_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> DocumentRead:
    doc = await _doc_for_org(
        session, doc_id=document_id, organization_id=ctx.organization_id
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found."
        )

    # Flip status optimistically so polling sees movement immediately.
    doc.status = DocumentStatus.processing
    doc.processing_started_at = datetime.now(timezone.utc)
    doc.processing_completed_at = None
    doc.processing_error = None
    await session.commit()
    await session.refresh(doc)

    audit(
        "process",
        resource="document",
        resource_id=str(doc.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        meta={"trigger": "manual"},
    )

    background_tasks.add_task(process_document, doc.id)
    return _doc_to_read(doc, chunk_count=await _chunk_count_for_doc(session, doc.id))


@router.get(
    "/api/documents/{document_id}/chunks",
    response_model=list[ChunkRead],
    summary="List chunks for a document",
    description=(
        "Returns chunks ordered by `chunk_index`. Empty until chunking lands "
        "in a later phase."
    ),
)
async def list_chunks(
    document_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> list[ChunkRead]:
    doc = await _doc_for_org(
        session, doc_id=document_id, organization_id=ctx.organization_id
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found."
        )
    rows = (
        await session.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc.id)
            .order_by(asc(DocumentChunk.chunk_index))
            .limit(limit)
        )
    ).all()
    return [ChunkRead.model_validate(c, from_attributes=True) for c in rows]


@router.delete(
    "/api/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Soft-delete a document",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def delete_document(
    document_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> Response:
    doc = await _doc_for_org(
        session, doc_id=document_id, organization_id=ctx.organization_id
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found."
        )
    doc.deleted_at = datetime.now(timezone.utc)
    await session.commit()
    audit(
        "delete",
        resource="document",
        resource_id=str(document_id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ─────────────────── Dashboard stats ───────────────────


@router.get(
    "/api/knowledge/stats",
    response_model=KnowledgeStats,
    summary="Dashboard counters",
    description="Totals for the caller's organization: knowledge bases, documents, chunks.",
)
async def knowledge_stats(
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> KnowledgeStats:
    kbs = int(
        await session.scalar(
            select(func.count(KnowledgeBase.id))
            .where(KnowledgeBase.organization_id == ctx.organization_id)
            .where(KnowledgeBase.deleted_at.is_(None))
        )
        or 0
    )
    docs = int(
        await session.scalar(
            select(func.count(Document.id))
            .where(Document.organization_id == ctx.organization_id)
            .where(Document.deleted_at.is_(None))
        )
        or 0
    )
    chunks = int(
        await session.scalar(
            select(func.count(DocumentChunk.id))
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(Document.organization_id == ctx.organization_id)
            .where(Document.deleted_at.is_(None))
        )
        or 0
    )
    embeddings = int(
        await session.scalar(
            select(func.count(DocumentChunk.id))
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(Document.organization_id == ctx.organization_id)
            .where(Document.deleted_at.is_(None))
            .where(DocumentChunk.embedding.is_not(None))
        )
        or 0
    )
    return KnowledgeStats(
        total_knowledge_bases=kbs,
        total_documents=docs,
        total_chunks=chunks,
        total_embeddings=embeddings,
    )
