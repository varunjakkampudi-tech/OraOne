"""Durable waits and interrupted-run recovery for the workflow engine.

Delay steps are persisted, never slept: :func:`resume_due_waits` (called
by the scheduler tick) resumes runs whose wait has elapsed.
:func:`reap_interrupted_runs` recovers runs left in "running" by a
stopped worker.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import select, update

from app.database.models.workflow import (
    RunStatus,
    RunStepStatus,
    StepType,
    WorkflowRun,
    WorkflowRunStep,
)
from app.services.workflow.common import (
    _maker,
    _safe_json,
    _type_value,
    _utcnow,
    _wait_is_due,
)
from app.services.workflow.outbound import ensure_default_senders
from app.services.workflow.runner import _enqueue_run_finished, _load, _run_loop
from app.database.rls import service_session

log = logging.getLogger("app.workflow")


async def resume_due_waits(now: Optional[datetime] = None) -> int:
    """Resume durable waits whose time has come. Called by the scheduler tick."""
    now = now or _utcnow()
    ensure_default_senders()
    Maker = _maker()
    async with service_session(Maker, reason="workflow_waits") as session:
        candidates = list(
            (
                await session.scalars(
                    select(WorkflowRunStep)
                    .join(WorkflowRun, WorkflowRun.id == WorkflowRunStep.run_id)
                    .where(
                        WorkflowRunStep.status == RunStepStatus.running,
                        WorkflowRunStep.type == StepType.delay,
                        WorkflowRun.status == RunStatus.running,
                    )
                    .limit(200)
                )
            ).all()
        )
    due = [(s.run_id, s.id) for s in candidates if _wait_is_due(s, now)]
    resumed = 0
    for run_id, step_id in due:
        try:
            if await _resume_wait(run_id, step_id, now):
                resumed += 1
        except Exception as exc:  # noqa: BLE001 - one bad run must not stop the rest
            log.exception("resuming wait step %s failed: %s", step_id, exc)
    return resumed


async def _resume_wait(run_id: uuid.UUID, step_id: uuid.UUID, now: datetime) -> bool:
    Maker = _maker()
    async with service_session(Maker, reason="workflow_resume_wait") as session:
        claim = await session.execute(
            update(WorkflowRunStep)
            .where(
                WorkflowRunStep.id == step_id,
                WorkflowRunStep.status == RunStepStatus.running,
            )
            .values(status=RunStepStatus.completed, finished_at=now)
            .execution_options(synchronize_session=False)
        )
        if (getattr(claim, "rowcount", 0) or 0) != 1:
            await session.rollback()
            return False
        run, workflow, steps = await _load(session, run_id)
        idx = next((i for i, s in enumerate(steps) if s.id == step_id), None)
        if (
            run is None
            or workflow is None
            or idx is None
            or run.status != RunStatus.running
        ):
            await session.commit()
            return False
        steps[idx].output = _safe_json(
            {"waited": True, "reason": "Wait finished. The run continued."}
        )
        run.steps_completed += 1
        context: dict[str, Any] = dict(run.output or {})
        await session.commit()
        await _run_loop(session, workflow, run, steps, context, start_index=idx + 1)
        return True


# A worker that dies mid-run leaves the run in "running". Nothing else recovers it,
# so this sweep does. The rule for each stuck run depends on what had already started:
#   - no step started         -> nothing external ran, so the run is queued again.
#   - every step finished     -> the run is marked completed (the crash came after the end).
#   - a step was in progress  -> the run is marked failed as interrupted, and is NOT
#                                retried, because an external action may already have run.
# Runs paused on a durable delay are left alone; resume_due_waits resumes them.

INTERRUPTED_RUN_AFTER = timedelta(minutes=15)


INTERRUPTED_REASON = (
    "The run was interrupted by a worker restart. It was not retried automatically, "
    "because an external action in it may already have happened."
)


async def reap_interrupted_runs(
    now: Optional[datetime] = None, *, limit: int = 50
) -> dict:
    """Recover runs left in "running" by a stopped worker. Returns how many were handled."""
    now = now or _utcnow()
    cutoff = now - INTERRUPTED_RUN_AFTER
    counts = {"requeued": 0, "completed": 0, "failed": 0, "waiting": 0}
    Maker = _maker()
    async with service_session(Maker, reason="workflow_reap") as session:
        runs = list(
            (
                await session.scalars(
                    select(WorkflowRun)
                    .where(WorkflowRun.status == RunStatus.running)
                    .where(WorkflowRun.started_at < cutoff)
                    .order_by(WorkflowRun.started_at)
                    .limit(limit)
                )
            ).all()
        )
        for run in runs:
            steps = list(
                (
                    await session.scalars(
                        select(WorkflowRunStep)
                        .where(WorkflowRunStep.run_id == run.id)
                        .order_by(WorkflowRunStep.order_index)
                    )
                ).all()
            )
            if any(
                s.status == RunStepStatus.running
                and _type_value(s.type) == StepType.delay.value
                for s in steps
            ):
                counts["waiting"] += 1
                continue
            in_progress = [s for s in steps if s.status == RunStepStatus.running]
            started = [s for s in steps if s.status != RunStepStatus.pending]
            if not started:
                run.status = RunStatus.queued
                run.started_at = None
                counts["requeued"] += 1
                continue
            if not in_progress and all(
                s.status in (RunStepStatus.completed, RunStepStatus.skipped)
                for s in steps
            ):
                prior_status = run.status
                run.status = RunStatus.completed
                run.finished_at = now
                _enqueue_run_finished(session, run, prior_status=prior_status)
                counts["completed"] += 1
                continue
            for step in in_progress:
                step.status = RunStepStatus.failed
                step.error_message = INTERRUPTED_REASON
                step.finished_at = now
            prior_status = run.status
            run.status = RunStatus.failed
            run.error_message = INTERRUPTED_REASON
            run.finished_at = now
            _enqueue_run_finished(session, run, prior_status=prior_status)
            counts["failed"] += 1
            log.warning("workflow run %s marked interrupted", run.id)
        await session.commit()
    return counts
