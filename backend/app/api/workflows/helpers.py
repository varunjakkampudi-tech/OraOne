"""Workflow API shared helpers (split from routes.py)."""

from __future__ import annotations

import logging
import uuid
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.workflow import (
    StepType,
    Workflow,
    WorkflowStatus,
    WorkflowStep,
    WorkflowTrigger,
)
from app.database.repositories.workflow_repository import WorkflowRepository
from app.middleware.org_context import OrgContext
from app.schemas.workflows import (
    StepCreate,
    StepRead,
    WorkflowDetail,
    WorkflowRead,
)
from app.services.workflow_engine import ACTION_STEP_TYPES, normalise_step_type
from app.services.workflow_triggers import SUPPORTED_EVENTS

log = logging.getLogger("app.workflows")

_VALID_STEP_TYPES = {t.value for t in StepType} | set(ACTION_STEP_TYPES)
_VALID_TRIGGERS = {t.value for t in WorkflowTrigger}
_VALID_STATUSES = {s.value for s in WorkflowStatus}


def _repo(session: AsyncSession, ctx: OrgContext) -> WorkflowRepository:
    return WorkflowRepository(session, ctx.organization_id)


def _validate_trigger(trigger_type: str, trigger_config: Optional[dict]) -> None:
    """Event triggers must name an event the engine can fire."""
    if trigger_type == WorkflowTrigger.event.value:
        event = (trigger_config or {}).get("event")
        if event not in SUPPORTED_EVENTS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Event triggers need trigger_config.event set to one of {list(SUPPORTED_EVENTS)}.",
            )


def _validate_step(step: StepCreate) -> None:
    if step.type not in _VALID_STEP_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown step type '{step.type}'. Allowed: {sorted(_VALID_STEP_TYPES)}",
        )


def _detail(workflow: Workflow, steps: list[WorkflowStep]) -> WorkflowDetail:
    data = WorkflowRead.model_validate(workflow).model_dump()
    data["steps"] = [StepRead.model_validate(s) for s in steps]
    return WorkflowDetail(**data)


def _snapshot(workflow: Workflow, steps: list[WorkflowStep]) -> dict:
    """Capture a workflow definition for the version history."""
    return {
        "name": workflow.name,
        "description": workflow.description,
        "trigger_type": workflow.trigger_type.value
        if hasattr(workflow.trigger_type, "value")
        else str(workflow.trigger_type),
        "trigger_config": dict(workflow.trigger_config or {}),
        "steps": [
            {
                "type": s.type.value if hasattr(s.type, "value") else str(s.type),
                "name": s.name,
                "config": dict(s.config or {}),
                "order_index": s.order_index,
            }
            for s in steps
        ],
    }


def _materialise_steps(
    workflow: Workflow, organization_id: uuid.UUID, steps: list[StepCreate]
) -> list[WorkflowStep]:
    out: list[WorkflowStep] = []
    for i, step in enumerate(steps):
        stored_type, stored_config = normalise_step_type(step.type, step.config or {})
        out.append(
            WorkflowStep(
                workflow_id=workflow.id,
                organization_id=organization_id,
                order_index=step.order_index if step.order_index is not None else i,
                type=stored_type,
                name=step.name.strip(),
                config=stored_config,
            )
        )
    return out
