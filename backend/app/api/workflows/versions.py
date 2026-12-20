"""Workflow version-history endpoints: list / rollback (split from routes.py)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.workflows.helpers import (
    _VALID_STEP_TYPES,
    _VALID_TRIGGERS,
    _detail,
    _repo,
    _snapshot,
)
from app.database.models.workflow import (
    StepType,
    WorkflowStep,
    WorkflowTrigger,
    WorkflowVersion,
)
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_role,
)
from app.schemas.workflows import (
    WorkflowDetail,
    WorkflowVersionListResponse,
    WorkflowVersionRead,
)
from app.services.audit import audit

router = APIRouter(tags=["workflows"])


@router.get(
    "/api/workflows/{workflow_id}/versions",
    response_model=WorkflowVersionListResponse,
    summary="List a workflow's version history",
)
async def list_versions(
    workflow_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WorkflowVersionListResponse:
    repo = _repo(session, ctx)
    workflow = await repo.get(workflow_id)
    if workflow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found."
        )
    rows = await repo.list_versions(workflow_id)
    return WorkflowVersionListResponse(
        items=[WorkflowVersionRead.model_validate(v) for v in rows],
        total=len(rows),
    )


@router.post(
    "/api/workflows/{workflow_id}/versions/{version}/rollback",
    response_model=WorkflowDetail,
    summary="Roll a workflow back to a previous version",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def rollback_version(
    workflow_id: uuid.UUID,
    version: int,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WorkflowDetail:
    repo = _repo(session, ctx)
    workflow = await repo.get(workflow_id)
    if workflow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found."
        )
    target = await repo.get_version(workflow_id, version)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Version not found."
        )

    snap = dict(target.snapshot or {})

    # Snapshot the current state first so the rollback itself is reversible.
    current_steps = await repo.steps_for(workflow_id)
    next_no = await repo.next_version_number(workflow_id)
    session.add(
        WorkflowVersion(
            workflow_id=workflow.id,
            organization_id=ctx.organization_id,
            version=next_no,
            snapshot=_snapshot(workflow, current_steps),
            created_by=ctx.user_id,
        )
    )

    # Apply the target snapshot.
    if snap.get("name"):
        workflow.name = str(snap["name"])
    workflow.description = snap.get("description")
    if snap.get("trigger_type") in _VALID_TRIGGERS:
        workflow.trigger_type = WorkflowTrigger(snap["trigger_type"])
    workflow.trigger_config = snap.get("trigger_config") or {}

    for s in current_steps:
        await session.delete(s)
    await session.flush()

    snap_steps = snap.get("steps") or []
    for i, st in enumerate(snap_steps):
        stype = st.get("type")
        if stype not in _VALID_STEP_TYPES:
            continue
        session.add(
            WorkflowStep(
                workflow_id=workflow.id,
                organization_id=ctx.organization_id,
                order_index=st.get("order_index", i),
                type=StepType(stype),
                name=str(st.get("name") or "Step"),
                config=st.get("config") or {},
            )
        )

    await session.commit()
    await session.refresh(workflow)
    steps = await repo.steps_for(workflow_id)

    audit(
        "rollback",
        resource="workflow",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        resource_id=str(workflow.id),
        meta={"to_version": version},
    )
    return _detail(workflow, steps)
