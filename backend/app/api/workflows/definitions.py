"""Workflow definition endpoints: list / create / analytics / get / update / delete.

Split from routes.py; registration order matches the original module.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.workflows.helpers import (
    _VALID_STATUSES,
    _VALID_TRIGGERS,
    _detail,
    _materialise_steps,
    _repo,
    _snapshot,
    _validate_step,
    _validate_trigger,
)
from app.database.models.workflow import (
    Workflow,
    WorkflowStatus,
    WorkflowTrigger,
    WorkflowVersion,
)
from app.database.repositories.workflow_repository import WorkflowRepository
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_role,
)
from app.middleware.project_context import ProjectContext, get_current_project
from app.schemas.workflows import (
    WorkflowAnalytics,
    WorkflowCreate,
    WorkflowDetail,
    WorkflowListResponse,
    WorkflowRead,
    WorkflowUpdate,
)
from app.services import usage_service
from app.services.audit import audit

router = APIRouter(tags=["workflows"])


@router.get(
    "/api/workflows", response_model=WorkflowListResponse, summary="List workflows"
)
async def list_workflows(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> WorkflowListResponse:
    ctx = pctx.org
    repo = WorkflowRepository(session, ctx.organization_id, pctx.project_id)
    rows = await repo.list(limit=limit, offset=offset)
    total = await repo.count()
    return WorkflowListResponse(
        items=[WorkflowRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/api/workflows",
    response_model=WorkflowDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create a workflow",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def create_workflow(
    payload: WorkflowCreate,
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> WorkflowDetail:
    ctx = pctx.org
    if payload.trigger_type not in _VALID_TRIGGERS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown trigger '{payload.trigger_type}'.",
        )
    _validate_trigger(payload.trigger_type, payload.trigger_config)
    for step in payload.steps:
        _validate_step(step)

    # Phase 12 Module 2: enforce the plan's workflow quota before creating.
    await usage_service.enforce_quota(session, ctx.organization_id, "workflows")

    workflow = Workflow(
        organization_id=ctx.organization_id,
        project_id=pctx.project_id,
        name=payload.name.strip(),
        description=payload.description,
        trigger_type=WorkflowTrigger(payload.trigger_type),
        trigger_config=payload.trigger_config or {},
        created_by=ctx.user_id,
    )
    session.add(workflow)
    await session.flush()

    steps = _materialise_steps(workflow, ctx.organization_id, payload.steps)
    for s in steps:
        session.add(s)
    await session.commit()
    await session.refresh(workflow)

    audit(
        "create",
        resource="workflow",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        resource_id=str(workflow.id),
        after={"name": workflow.name, "steps": len(steps)},
    )
    return _detail(workflow, steps)


@router.get(
    "/api/workflows/analytics",
    response_model=WorkflowAnalytics,
    summary="Workflow analytics for the organization",
)
async def workflow_analytics(
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WorkflowAnalytics:
    repo = _repo(session, ctx)
    data = await repo.analytics()
    return WorkflowAnalytics(**data)


@router.get(
    "/api/workflows/{workflow_id}",
    response_model=WorkflowDetail,
    summary="Get a workflow",
)
async def get_workflow(
    workflow_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WorkflowDetail:
    repo = _repo(session, ctx)
    workflow = await repo.get(workflow_id)
    if workflow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found."
        )
    steps = await repo.steps_for(workflow_id)
    return _detail(workflow, steps)


@router.patch(
    "/api/workflows/{workflow_id}",
    response_model=WorkflowDetail,
    summary="Update a workflow",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def update_workflow(
    workflow_id: uuid.UUID,
    payload: WorkflowUpdate,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WorkflowDetail:
    repo = _repo(session, ctx)
    workflow = await repo.get(workflow_id)
    if workflow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found."
        )
    if payload.trigger_type is not None or payload.trigger_config is not None:
        _validate_trigger(
            payload.trigger_type or workflow.trigger_type.value,
            payload.trigger_config
            if payload.trigger_config is not None
            else workflow.trigger_config,
        )

    # Snapshot the current definition into version history before mutating.
    current_steps = await repo.steps_for(workflow_id)
    version_no = await repo.next_version_number(workflow_id)
    session.add(
        WorkflowVersion(
            workflow_id=workflow.id,
            organization_id=ctx.organization_id,
            version=version_no,
            snapshot=_snapshot(workflow, current_steps),
            created_by=ctx.user_id,
        )
    )

    if payload.name is not None:
        workflow.name = payload.name.strip()
    if payload.description is not None:
        workflow.description = payload.description
    if payload.status is not None:
        if payload.status not in _VALID_STATUSES:
            raise HTTPException(
                status_code=422, detail=f"Unknown status '{payload.status}'."
            )
        workflow.status = WorkflowStatus(payload.status)
    if payload.trigger_type is not None:
        if payload.trigger_type not in _VALID_TRIGGERS:
            raise HTTPException(
                status_code=422, detail=f"Unknown trigger '{payload.trigger_type}'."
            )
        workflow.trigger_type = WorkflowTrigger(payload.trigger_type)
    if payload.trigger_config is not None:
        workflow.trigger_config = payload.trigger_config

    if payload.steps is not None:
        for step in payload.steps:
            _validate_step(step)
        # Replace the whole step list (delete-orphan handles removal).
        existing = await repo.steps_for(workflow_id)
        for s in existing:
            await session.delete(s)
        await session.flush()
        for s in _materialise_steps(workflow, ctx.organization_id, payload.steps):
            session.add(s)

    await session.commit()
    await session.refresh(workflow)
    steps = await repo.steps_for(workflow_id)

    audit(
        "update",
        resource="workflow",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        resource_id=str(workflow.id),
    )
    return _detail(workflow, steps)


@router.delete(
    "/api/workflows/{workflow_id}",
    summary="Delete a workflow",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def delete_workflow(
    workflow_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    from datetime import datetime, timezone

    repo = _repo(session, ctx)
    workflow = await repo.get(workflow_id)
    if workflow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found."
        )
    workflow.deleted_at = datetime.now(timezone.utc)
    await session.commit()
    audit(
        "delete",
        resource="workflow",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        resource_id=str(workflow_id),
    )
    return {"deleted": True}
