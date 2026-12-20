"""Public API knowledge/documents/websites/search/workflows/widgets/integrations/usage endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.api_key import ApiKey
from app.database.models.document import Document
from app.database.models.integration import Integration
from app.database.models.knowledge_base import KnowledgeBase
from app.database.models.website import Website
from app.database.models.widget import Widget
from app.database.models.workflow import (
    RunStatus,
    Workflow,
    WorkflowRun,
    WorkflowRunStep,
    WorkflowStep,
    WorkflowTrigger,
)
from app.database.session import get_db
from app.services import (
    analytics_service,
    usage_service,
)
from app.services.workflow_engine import execute_run

from app.api.public_api.helpers import (
    SearchRequest,
    WorkflowRunRequest,
    _iso,
    _org_wide_only,
    _owns,
    _scoped,
    require_api_scope,
)

router = APIRouter(prefix="/api/v1", tags=["public-api"])


# ── knowledge bases ──────────────────────────────────────────────────────────
@router.get("/knowledge-bases")
async def list_kbs_v1(
    limit: int = Query(50, ge=1, le=200),
    key: ApiKey = Depends(require_api_scope("knowledge:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = await session.scalars(
        select(KnowledgeBase)
        .where(
            KnowledgeBase.organization_id == key.organization_id,
            *_scoped(KnowledgeBase, key),
            KnowledgeBase.deleted_at.is_(None),
        )
        .order_by(KnowledgeBase.created_at.desc())
        .limit(limit)
    )
    data = [
        {
            "id": str(k.id),
            "name": k.name,
            "description": k.description,
            "status": k.status.value if k.status else None,
            "created_at": _iso(k.created_at),
        }
        for k in rows
    ]
    return {"object": "list", "count": len(data), "data": data}


# ── documents ────────────────────────────────────────────────────────────────
@router.get("/documents")
async def list_documents_v1(
    knowledge_base_id: Optional[uuid.UUID] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    key: ApiKey = Depends(require_api_scope("documents:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    stmt = select(Document).where(
        Document.organization_id == key.organization_id,
        *_scoped(Document, key),
        Document.deleted_at.is_(None),
    )
    if knowledge_base_id is not None:
        stmt = stmt.where(Document.knowledge_base_id == knowledge_base_id)
    rows = await session.scalars(stmt.order_by(Document.created_at.desc()).limit(limit))
    data = [
        {
            "id": str(d.id),
            "knowledge_base_id": str(d.knowledge_base_id),
            "filename": d.filename,
            "file_type": d.file_type,
            "file_size": d.file_size,
            "status": d.status.value if d.status else None,
            "source": d.source,
            "created_at": _iso(d.created_at),
        }
        for d in rows
    ]
    return {"object": "list", "count": len(data), "data": data}


# ── websites ─────────────────────────────────────────────────────────────────
@router.get("/websites")
async def list_websites_v1(
    limit: int = Query(50, ge=1, le=200),
    key: ApiKey = Depends(require_api_scope("websites:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = await session.scalars(
        select(Website)
        .where(
            Website.organization_id == key.organization_id,
            *_scoped(Website, key),
            Website.deleted_at.is_(None),
        )
        .order_by(Website.created_at.desc())
        .limit(limit)
    )
    data = [
        {
            "id": str(w.id),
            "name": w.name,
            "base_url": w.base_url,
            "status": w.status,
            "pages_count": w.pages_count,
            "last_crawled_at": _iso(w.last_crawled_at),
            "created_at": _iso(w.created_at),
        }
        for w in rows
    ]
    return {"object": "list", "count": len(data), "data": data}


# ── search ───────────────────────────────────────────────────────────────────
@router.post("/search")
async def search_v1(
    payload: SearchRequest,
    request: Request,
    key: ApiKey = Depends(require_api_scope("search:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    from app.services import rag_service
    from app.services.project_scope import resolve_project_id

    project_id = await resolve_project_id(session, key.organization_id, key.project_id)
    chunks = await rag_service.hybrid_search(
        session,
        payload.query,
        key.organization_id,
        project_id=project_id,
        knowledge_base_ids=payload.knowledge_base_ids,
        top_k=payload.top_k,
        source_types=payload.source_types,
    )
    sources = rag_service.dedupe_sources(chunks)
    return {
        "object": "search.results",
        "query": payload.query,
        "count": len(sources),
        "confidence": rag_service.compute_confidence(chunks, payload.query),
        "results": sources,
    }


# ── workflows ────────────────────────────────────────────────────────────────
@router.get("/workflows")
async def list_workflows_v1(
    limit: int = Query(50, ge=1, le=200),
    key: ApiKey = Depends(require_api_scope("workflows:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = await session.scalars(
        select(Workflow)
        .where(
            Workflow.organization_id == key.organization_id,
            *_scoped(Workflow, key),
            Workflow.deleted_at.is_(None),
        )
        .order_by(Workflow.created_at.desc())
        .limit(limit)
    )
    data = [
        {
            "id": str(w.id),
            "name": w.name,
            "description": w.description,
            "status": w.status.value if w.status else None,
            "run_count": w.run_count,
            "success_count": w.success_count,
            "last_run_at": _iso(w.last_run_at),
        }
        for w in rows
    ]
    return {"object": "list", "count": len(data), "data": data}


@router.post("/workflows/{workflow_id}/run", status_code=status.HTTP_202_ACCEPTED)
async def run_workflow_v1(
    workflow_id: uuid.UUID,
    payload: WorkflowRunRequest,
    background: BackgroundTasks,
    key: ApiKey = Depends(require_api_scope("workflows:execute")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    workflow = await session.get(Workflow, workflow_id)
    if workflow is None or not _owns(workflow, key) or workflow.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found."
        )
    steps = list(
        await session.scalars(
            select(WorkflowStep)
            .where(WorkflowStep.workflow_id == workflow.id)
            .order_by(WorkflowStep.order_index.asc())
        )
    )
    if not steps:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Workflow has no steps."
        )

    trigger = getattr(WorkflowTrigger, "api", WorkflowTrigger.manual)
    run = WorkflowRun(
        workflow_id=workflow.id,
        organization_id=key.organization_id,
        status=RunStatus.queued,
        trigger=trigger,
        input=payload.input or {},
        steps_total=len(steps),
    )
    session.add(run)
    await session.flush()
    for step in steps:
        session.add(
            WorkflowRunStep(
                run_id=run.id,
                organization_id=key.organization_id,
                step_id=step.id,
                order_index=step.order_index,
                type=step.type,
                name=step.name,
                config=step.config or {},
            )
        )
    await session.commit()
    background.add_task(execute_run, run.id)

    response = {"object": "workflow.run", "run_id": str(run.id), "status": "queued"}
    return response


# ── widgets ──────────────────────────────────────────────────────────────────
@router.get("/widgets")
async def list_widgets_v1(
    limit: int = Query(50, ge=1, le=200),
    key: ApiKey = Depends(require_api_scope("widgets:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = await session.scalars(
        select(Widget)
        .where(
            Widget.organization_id == key.organization_id,
            *_scoped(Widget, key),
            Widget.deleted_at.is_(None),
        )
        .order_by(Widget.created_at.desc())
        .limit(limit)
    )
    data = [
        {
            "id": str(w.id),
            "name": w.name,
            "public_key": w.public_key,
            "status": w.status,
            "widget_type": w.widget_type,
            "agent_id": str(w.agent_id) if w.agent_id else None,
            "published_at": _iso(w.published_at),
        }
        for w in rows
    ]
    return {"object": "list", "count": len(data), "data": data}


# ── integrations ─────────────────────────────────────────────────────────────
@router.get("/integrations")
async def list_integrations_v1(
    limit: int = Query(50, ge=1, le=200),
    key: ApiKey = Depends(require_api_scope("integrations:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = await session.scalars(
        select(Integration)
        .where(
            Integration.organization_id == key.organization_id,
            *_scoped(Integration, key),
            Integration.deleted_at.is_(None),
        )
        .order_by(Integration.created_at.desc())
        .limit(limit)
    )
    data = [
        {
            "id": str(i.id),
            "provider": i.provider,
            "category": i.category,
            "type": i.type.value if i.type else None,
            "status": i.status.value if i.status else None,
            "external_account": i.external_account,
            "last_synced_at": _iso(i.last_synced_at),
        }
        for i in rows
    ]
    return {"object": "list", "count": len(data), "data": data}


# ── usage & analytics ────────────────────────────────────────────────────────
@router.get("/usage")
async def usage_v1(
    key: ApiKey = Depends(require_api_scope("usage:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    _org_wide_only(key)
    return await usage_service.usage_snapshot(session, key.organization_id)


@router.get("/analytics/overview")
async def analytics_v1(
    days: int = Query(30, ge=1, le=90),
    key: ApiKey = Depends(require_api_scope("analytics:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    _org_wide_only(key)
    return await analytics_service.org_overview(session, key.organization_id, days)


@router.get("/analytics/{module}")
async def analytics_module_v1(
    module: str,
    days: int = Query(30, ge=1, le=90),
    key: ApiKey = Depends(require_api_scope("analytics:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    fn = analytics_service.MODULE_FUNCTIONS.get(module)
    if fn is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown analytics module '{module}'.",
        )
    _org_wide_only(key)
    return await fn(session, key.organization_id, days)
