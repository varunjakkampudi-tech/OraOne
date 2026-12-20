"""Workflow run endpoints: trigger / list / detail / approval (split from routes.py)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.workflows.helpers import _repo
from app.database.models.workflow import (
    RunStatus,
    WorkflowRun,
    WorkflowRunStep,
    WorkflowTrigger,
)
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_role,
)
from app.schemas.workflows import (
    ApprovalDecision,
    RunDetail,
    RunListResponse,
    RunRead,
    RunRequest,
    RunStepRead,
)
from app.services.audit import audit
from app.services.workflow_engine import execute_run, resume_run

router = APIRouter(tags=["workflows"])


@router.post(
    "/api/workflows/{workflow_id}/run",
    response_model=RunRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger a workflow run",
    dependencies=[Depends(require_role("owner", "admin", "member"))],
)
async def run_workflow(
    workflow_id: uuid.UUID,
    payload: RunRequest,
    background: BackgroundTasks,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> RunRead:
    repo = _repo(session, ctx)
    workflow = await repo.get(workflow_id)
    if workflow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found."
        )
    steps = await repo.steps_for(workflow_id)
    if not steps:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Workflow has no steps."
        )

    run = WorkflowRun(
        workflow_id=workflow.id,
        organization_id=ctx.organization_id,
        status=RunStatus.queued,
        trigger=WorkflowTrigger.manual,
        triggered_by=ctx.user_id,
        input=payload.input or {},
        steps_total=len(steps),
    )
    session.add(run)
    await session.flush()

    for step in steps:
        session.add(
            WorkflowRunStep(
                run_id=run.id,
                organization_id=ctx.organization_id,
                step_id=step.id,
                order_index=step.order_index,
                type=step.type,
                name=step.name,
                config=step.config or {},
            )
        )
    await session.commit()
    await session.refresh(run)

    background.add_task(execute_run, run.id)

    audit(
        "run",
        resource="workflow",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        resource_id=str(workflow.id),
        meta={"run_id": str(run.id)},
    )
    return RunRead.model_validate(run)


@router.get(
    "/api/workflows/{workflow_id}/runs",
    response_model=RunListResponse,
    summary="List runs for a workflow",
)
async def list_runs(
    workflow_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> RunListResponse:
    repo = _repo(session, ctx)
    workflow = await repo.get(workflow_id)
    if workflow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found."
        )
    rows = await repo.list_runs(workflow_id=workflow_id, limit=limit, offset=offset)
    total = await repo.count_runs(workflow_id=workflow_id)
    return RunListResponse(
        items=[RunRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/api/workflows/runs/{run_id}",
    response_model=RunDetail,
    summary="Get a run with its step timeline",
)
async def get_run(
    run_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> RunDetail:
    repo = _repo(session, ctx)
    run = await repo.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Run not found."
        )
    run_steps = await repo.run_steps_for(run_id)
    data = RunRead.model_validate(run).model_dump()
    data["run_steps"] = [RunStepRead.model_validate(s) for s in run_steps]
    return RunDetail(**data)


@router.post(
    "/api/workflows/runs/{run_id}/decision",
    response_model=RunDetail,
    summary="Approve or reject a paused run",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def decide_run(
    run_id: uuid.UUID,
    payload: ApprovalDecision,
    background: BackgroundTasks,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> RunDetail:
    repo = _repo(session, ctx)
    run = await repo.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Run not found."
        )
    if run.status != RunStatus.awaiting_approval:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This run is not awaiting approval.",
        )
    decision = payload.decision.strip().lower()
    if decision not in ("approve", "reject"):
        raise HTTPException(
            status_code=422, detail="decision must be 'approve' or 'reject'."
        )

    approved = decision == "approve"
    background.add_task(resume_run, run_id, approved=approved, note=payload.note or "")

    audit(
        "approve" if approved else "reject",
        resource="workflow_run",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        resource_id=str(run_id),
        meta={"workflow_id": str(run.workflow_id)},
    )

    run_steps = await repo.run_steps_for(run_id)
    data = RunRead.model_validate(run).model_dump()
    data["run_steps"] = [RunStepRead.model_validate(s) for s in run_steps]
    return RunDetail(**data)
