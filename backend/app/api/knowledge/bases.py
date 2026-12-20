"""Knowledge-base CRUD endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Response,
    status,
)
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.knowledge_base import KnowledgeBase, KnowledgeBaseStatus
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_role,
)
from app.core.permissions import Permission
from app.middleware.org_context import require_permission
from app.middleware.project_context import ProjectContext, get_current_project
from app.schemas.knowledge import (
    KnowledgeBaseCreate,
    KnowledgeBaseListResponse,
    KnowledgeBaseRead,
    KnowledgeBaseUpdate,
)
from app.services.search_terms import ilike
from app.services import usage_service
from app.services.audit import audit

from app.api.knowledge.helpers import _doc_count_for_kb, _kb_for_org, _parse_enum

router = APIRouter(tags=["knowledge"])

# ─────────────────── Knowledge Bases ───────────────────


@router.post(
    "/api/knowledge-bases",
    response_model=KnowledgeBaseRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a knowledge base",
    description=(
        "Creates an empty knowledge base. Documents are attached later via "
        "`POST /api/documents/upload`. Defaults `status` to `draft`."
    ),
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def create_knowledge_base(
    payload: KnowledgeBaseCreate,
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> KnowledgeBaseRead:
    ctx = pctx.org
    kb_status = (
        _parse_enum(KnowledgeBaseStatus, payload.status, field="status")
        if payload.status
        else KnowledgeBaseStatus.draft
    )
    # Phase 12 Module 2: enforce the plan's knowledge-base quota before creating.
    await usage_service.enforce_quota(session, ctx.organization_id, "knowledge_bases")
    kb = KnowledgeBase(
        organization_id=ctx.organization_id,
        project_id=pctx.project_id,
        name=payload.name,
        description=payload.description,
        status=kb_status,
    )
    session.add(kb)
    await session.commit()
    await session.refresh(kb)
    audit(
        "create",
        resource="knowledge_base",
        resource_id=str(kb.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after={"name": kb.name, "status": kb.status.value},
    )
    return KnowledgeBaseRead.model_validate({**kb.__dict__, "document_count": 0})


@router.get(
    "/api/knowledge-bases",
    response_model=KnowledgeBaseListResponse,
    summary="List knowledge bases",
    description=(
        "Paginated list. Free-text search via `q` matches `name` and `description`. "
        "Filter by `status`. Soft-deleted rows are excluded."
    ),
)
async def list_knowledge_bases(
    q: Optional[str] = Query(default=None, max_length=200),
    status_: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    sort: str = Query(
        default="-created_at",
        pattern="^-?(created_at|updated_at|name)$",
        description="Sort field. Prefix with `-` for descending.",
    ),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> KnowledgeBaseListResponse:
    ctx = pctx.org
    filters = [
        KnowledgeBase.organization_id == ctx.organization_id,
        KnowledgeBase.project_id == pctx.project_id,
        KnowledgeBase.deleted_at.is_(None),
    ]
    if q and q.strip():
        filters.append(
            or_(ilike(KnowledgeBase.name, q), ilike(KnowledgeBase.description, q))
        )
    if status_:
        filters.append(
            KnowledgeBase.status
            == _parse_enum(KnowledgeBaseStatus, status_, field="status")
        )

    total = int(
        await session.scalar(select(func.count(KnowledgeBase.id)).where(*filters)) or 0
    )

    sort_field = sort.lstrip("-")
    sort_dir = desc if sort.startswith("-") else asc
    col = {
        "created_at": KnowledgeBase.created_at,
        "updated_at": KnowledgeBase.updated_at,
        "name": KnowledgeBase.name,
    }[sort_field]

    rows = (
        await session.scalars(
            select(KnowledgeBase)
            .where(*filters)
            .order_by(sort_dir(col), sort_dir(KnowledgeBase.id))
            .limit(limit)
            .offset(offset)
        )
    ).all()

    items: list[KnowledgeBaseRead] = []
    for kb in rows:
        items.append(
            KnowledgeBaseRead.model_validate(
                {
                    **kb.__dict__,
                    "document_count": await _doc_count_for_kb(session, kb.id),
                }
            )
        )

    return KnowledgeBaseListResponse(
        items=items, total=total, limit=limit, offset=offset
    )


@router.get(
    "/api/knowledge-bases/{kb_id}",
    response_model=KnowledgeBaseRead,
    summary="Get one knowledge base",
)
async def get_knowledge_base(
    kb_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> KnowledgeBaseRead:
    kb = await _kb_for_org(session, kb_id=kb_id, organization_id=ctx.organization_id)
    if kb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found."
        )
    return KnowledgeBaseRead.model_validate(
        {**kb.__dict__, "document_count": await _doc_count_for_kb(session, kb.id)}
    )


@router.put(
    "/api/knowledge-bases/{kb_id}",
    response_model=KnowledgeBaseRead,
    summary="Update a knowledge base",
    description="Partial update — any omitted field is left unchanged.",
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def update_knowledge_base(
    kb_id: uuid.UUID,
    payload: KnowledgeBaseUpdate,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> KnowledgeBaseRead:
    kb = await _kb_for_org(session, kb_id=kb_id, organization_id=ctx.organization_id)
    if kb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found."
        )
    before = {"name": kb.name, "status": kb.status.value, "description": kb.description}
    if payload.name is not None:
        kb.name = payload.name
    if payload.description is not None:
        kb.description = payload.description
    if payload.status is not None:
        kb.status = _parse_enum(KnowledgeBaseStatus, payload.status, field="status")
    await session.commit()
    await session.refresh(kb)
    audit(
        "update",
        resource="knowledge_base",
        resource_id=str(kb.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        before=before,
        after={
            "name": kb.name,
            "status": kb.status.value,
            "description": kb.description,
        },
    )
    return KnowledgeBaseRead.model_validate(
        {**kb.__dict__, "document_count": await _doc_count_for_kb(session, kb.id)}
    )


@router.delete(
    "/api/knowledge-bases/{kb_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Soft-delete a knowledge base",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def delete_knowledge_base(
    kb_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> Response:
    kb = await _kb_for_org(session, kb_id=kb_id, organization_id=ctx.organization_id)
    if kb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found."
        )
    kb.deleted_at = datetime.now(timezone.utc)
    await session.commit()
    audit(
        "delete",
        resource="knowledge_base",
        resource_id=str(kb_id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
