"""Workflow run orchestration: entry points, the step loop, retries.

Runs execute sequentially in their own ``AsyncSession`` so they are safe
to launch from FastAPI ``BackgroundTasks``. Approval steps pause the run
for a human decision; delay steps persist a durable wait that the
scheduler resumes (see ``scheduling``).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import timedelta
from typing import Any, Optional, cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.lead import Lead
from app.database.models.workflow import (
    RunStatus,
    RunStepStatus,
    StepType,
    Workflow,
    WorkflowRun,
    WorkflowRunStep,
    WorkflowStatus,
    WorkflowTrigger,
)
from app.services.audit import audit
from app.services.workflow.ai_steps import (
    _step_agent_run,
    _step_ai_classify,
    _step_ai_extract,
    _step_ai_prompt,
    _step_ai_sentiment,
    _step_ai_summarize,
    _step_ai_translate,
    _step_kb_query,
)
from app.services.workflow.basic_steps import (
    _step_condition,
    _step_create_task,
    _step_notification,
    _step_transform,
)
from app.services.workflow.common import (
    _MAX_RETRIES,
    _MAX_RETRY_DELAY,
    StepSkipped,
    _Outcome,
    _describe_seconds,
    _maker,
    _needs_lead,
    _render,
    _safe_json,
    _type_value,
    _utcnow,
    _wait_seconds,
    lead_lookup_stmt,
)
from app.services.workflow.outbound import _step_send_message, ensure_default_senders
from app.database.models.webhook import WebhookEventType
from app.database.rls import service_session, stamp_org_context
from app.services import webhook_outbox
from app.services.workflow.webhook import _step_webhook

log = logging.getLogger("app.workflow")


async def execute_run(run_id: uuid.UUID) -> None:
    """Background entry point for a fresh run. Owns its own DB session."""
    ensure_default_senders()
    Maker = _maker()
    async with service_session(Maker, reason="workflow_run") as session:
        try:
            await _start(session, run_id)
        except Exception as exc:  # pragma: no cover - last-resort guard
            log.exception("workflow run %s crashed: %s", run_id, exc)
            await session.rollback()
            await _mark_run_failed(session, run_id, str(exc))


async def resume_run(run_id: uuid.UUID, *, approved: bool, note: str = "") -> None:
    """Resume a run that paused on a human-approval step."""
    ensure_default_senders()
    Maker = _maker()
    async with service_session(Maker, reason="workflow_resume") as session:
        try:
            await _resume(session, run_id, approved=approved, note=note)
        except Exception as exc:  # pragma: no cover - last-resort guard
            log.exception("workflow resume %s crashed: %s", run_id, exc)
            await session.rollback()
            await _mark_run_failed(session, run_id, str(exc))


async def _load(session: AsyncSession, run_id: uuid.UUID):
    run = await session.get(WorkflowRun, run_id)
    if run is None:
        return None, None, []
    # Claim/sweep ran in service context; pin the run's tenant for the job.
    await stamp_org_context(session, organization_id=run.organization_id)
    workflow = await session.get(Workflow, run.workflow_id)
    steps = list(
        (
            await session.scalars(
                select(WorkflowRunStep)
                .where(WorkflowRunStep.run_id == run.id)
                .order_by(WorkflowRunStep.order_index)
            )
        ).all()
    )
    return run, workflow, steps


async def _start(session: AsyncSession, run_id: uuid.UUID) -> None:
    if not await _claim_queued_run(session, run_id):
        log.info("workflow run %s is not queued; skipping", run_id)
        return
    run, workflow, steps = await _load(session, run_id)
    if run is None:
        log.warning("workflow run %s not found", run_id)
        return
    if workflow is None:
        await _mark_run_failed(session, run_id, "Workflow no longer exists.")
        return
    if (
        run.trigger == WorkflowTrigger.event
        and workflow.status != WorkflowStatus.active
    ):
        prior_status = run.status
        run.status = RunStatus.cancelled
        run.error_message = "The workflow was paused before this event ran."
        run.finished_at = _utcnow()
        _enqueue_run_finished(session, run, prior_status=prior_status)
        await session.commit()
        return

    context: dict[str, Any] = dict(run.input or {})
    context.setdefault(
        "trigger",
        run.trigger.value if hasattr(run.trigger, "value") else str(run.trigger),
    )
    await _run_loop(session, workflow, run, steps, context, start_index=0)


async def _resume(
    session: AsyncSession, run_id: uuid.UUID, *, approved: bool, note: str
) -> None:
    run, workflow, steps = await _load(session, run_id)
    if run is None or workflow is None:
        return
    if run.status != RunStatus.awaiting_approval:
        log.info("resume ignored: run %s is %s", run_id, run.status)
        return
    # Claim the pause before any step runs. Two decisions can both read the run as
    # waiting; only the one whose conditional UPDATE matches continues, so approval
    # steps and the sends after them run once.
    if not await _claim_awaiting_approval(session, run_id):
        log.info("resume ignored: run %s was already decided", run_id)
        return

    # Restore the paused context.
    context: dict[str, Any] = dict(run.output or {})

    idx = next(
        (i for i, s in enumerate(steps) if s.status == RunStepStatus.awaiting_approval),
        None,
    )
    if idx is None:
        await _finalize(session, workflow, run, context, failed=False, error=None)
        return

    astep = steps[idx]
    if not approved:
        astep.status = RunStepStatus.skipped
        astep.output = {
            "decision": "rejected",
            "note": note,
            "text": "Rejected by reviewer.",
        }
        astep.finished_at = _utcnow()
        prior_status = run.status
        run.status = RunStatus.cancelled
        run.error_message = (
            "Rejected at approval step." + (f" {note}" if note else "")
        )[:2000]
        run.finished_at = _utcnow()
        workflow.run_count += 1
        workflow.last_run_at = run.finished_at
        _enqueue_run_finished(session, run, prior_status=prior_status)
        await session.commit()
        _audit_run(workflow, run)
        return

    astep.status = RunStepStatus.completed
    astep.output = {
        "decision": "approved",
        "note": note,
        "text": "Approved by reviewer.",
    }
    astep.finished_at = _utcnow()
    run.steps_completed += 1
    run.status = RunStatus.running
    await session.commit()
    await _run_loop(session, workflow, run, steps, context, start_index=idx + 1)


async def _run_loop(
    session: AsyncSession,
    workflow: Workflow,
    run: WorkflowRun,
    steps: list[WorkflowRunStep],
    context: dict[str, Any],
    *,
    start_index: int,
) -> None:
    lead: Optional[Lead] = None
    lead_loaded = False

    for position in range(start_index, len(steps)):
        rstep = steps[position]
        stype = _type_value(rstep.type)
        cfg = dict(rstep.config or {})

        # Human-approval step: pause the run and persist context for resume.
        if stype == StepType.approval.value:
            rstep.status = RunStepStatus.awaiting_approval
            rstep.started_at = _utcnow()
            rstep.input = _safe_json(context)
            rstep.output = {
                "prompt": _render(
                    str(cfg.get("message", "Approval required.")), context
                ),
                "text": _render(str(cfg.get("message", "Approval required.")), context),
            }
            run.status = RunStatus.awaiting_approval
            run.output = _safe_json(context)  # checkpoint for resume
            await session.commit()
            _audit_run(workflow, run, extra={"paused": True})
            return

        if _needs_lead(stype, cfg) and not lead_loaded:
            lead = await _load_lead(session, workflow, context)
            lead_loaded = True

        rstep.status = RunStepStatus.running
        rstep.started_at = _utcnow()
        rstep.input = _safe_json(context)
        await session.commit()

        if stype == StepType.delay.value:
            try:
                seconds = _wait_seconds(cfg)
            except ValueError as exc:
                outcome = _Outcome("failed", reason=str(exc))
            else:
                if seconds > 0:
                    await _pause_for_wait(session, run, rstep, context, seconds)
                    return  # resumed later by resume_due_waits()
                outcome = _Outcome(
                    "completed",
                    output={
                        "waited_seconds": 0,
                        "reason": "No wait was set, so the run continued at once.",
                    },
                )
        else:
            outcome = await _attempt_step(session, workflow, rstep, cfg, context, lead)

        if outcome.status == "skipped":
            rstep.status = RunStepStatus.skipped
            rstep.output = _safe_json({**outcome.output, "reason": outcome.reason})
            rstep.error_message = None
            rstep.finished_at = _utcnow()
            await session.commit()
            continue

        if outcome.status == "failed":
            rstep.status = RunStepStatus.failed
            rstep.error_message = outcome.reason[:2000]
            rstep.output = _safe_json({**outcome.output, "reason": outcome.reason})
            rstep.finished_at = _utcnow()
            if cfg.get("continue_on_error"):
                await session.commit()
                continue
            await _skip_remaining(
                session, steps, position + 1, "Not run because an earlier step failed."
            )
            await _finalize(
                session,
                workflow,
                run,
                context,
                failed=True,
                error=outcome.reason[:2000],
            )
            return

        rstep.output = _safe_json(outcome.output)
        rstep.status = RunStepStatus.completed
        rstep.finished_at = _utcnow()
        run.steps_completed += 1

        # A condition that is not met ends the run; the rest is logged as skipped.
        if outcome.output.get("_stop"):
            await _skip_remaining(
                session,
                steps,
                position + 1,
                "Not run because an earlier condition was not met.",
            )
            await session.commit()
            break
        await session.commit()

    await _finalize(session, workflow, run, context, failed=False, error=None)


async def _finalize(
    session: AsyncSession,
    workflow: Workflow,
    run: WorkflowRun,
    context: dict[str, Any],
    *,
    failed: bool,
    error: Optional[str],
) -> None:
    prior_status = run.status
    run.status = RunStatus.failed if failed else RunStatus.completed
    run.error_message = error
    run.output = _safe_json(context)
    run.finished_at = _utcnow()

    workflow.run_count += 1
    workflow.last_run_at = run.finished_at
    if not failed:
        workflow.success_count += 1
    _enqueue_run_finished(session, run, prior_status=prior_status)
    await session.commit()
    _audit_run(workflow, run)


def _audit_run(
    workflow: Workflow, run: WorkflowRun, *, extra: Optional[dict] = None
) -> None:
    meta = {
        "run_id": str(run.id),
        "status": run.status.value,
        "steps": run.steps_completed,
    }
    if extra:
        meta.update(extra)
    audit(
        "run",
        resource="workflow",
        organization_id=str(workflow.organization_id),
        user_id=str(run.triggered_by) if run.triggered_by else "system",
        resource_id=str(workflow.id),
        meta=meta,
    )


_TERMINAL_RUN_STATUSES = frozenset(
    {RunStatus.completed, RunStatus.failed, RunStatus.cancelled}
)


def _enqueue_run_finished(
    session: AsyncSession, run: WorkflowRun, *, prior_status: RunStatus
) -> None:
    """Queue ``workflow.finished`` in the caller's transaction.

    Fires once, on the transition into a terminal state (completed,
    failed or cancelled — the payload ``status`` says which), never on
    a step and never again for a run that was already terminal.
    """
    if prior_status in _TERMINAL_RUN_STATUSES:
        return
    webhook_outbox.enqueue(
        session,
        organization_id=run.organization_id,
        event=WebhookEventType.WORKFLOW_FINISHED,
        data={
            "workflow_id": str(run.workflow_id),
            "run_id": str(run.id),
            "status": run.status.value,
            "steps_completed": run.steps_completed,
            "steps_total": run.steps_total,
        },
    )


async def _mark_run_failed(
    session: AsyncSession, run_id: uuid.UUID, message: str
) -> None:
    run = await session.get(WorkflowRun, run_id)
    if run is None or run.status in _TERMINAL_RUN_STATUSES:
        # Already finished (e.g. the crash came after the terminal
        # commit): keep the recorded outcome and do not fire twice.
        return
    prior_status = run.status
    run.status = RunStatus.failed
    run.error_message = message[:2000]
    run.finished_at = _utcnow()
    _enqueue_run_finished(session, run, prior_status=prior_status)
    await session.commit()


async def _run_step(
    session: AsyncSession,
    workflow: Workflow,
    rstep: WorkflowRunStep,
    context: dict[str, Any],
    lead: Optional[Lead] = None,
) -> dict[str, Any]:
    cfg = dict(rstep.config or {})
    stype = _type_value(rstep.type)
    action = cfg.get("action")

    if stype == StepType.notification.value and action == "send_message":
        return await _step_send_message(session, workflow, cfg, context, lead)
    if stype == StepType.transform.value and action == "create_task":
        return await _step_create_task(session, workflow, cfg, context, lead)

    if stype == StepType.ai_prompt.value:
        return await _step_ai_prompt(session, workflow, cfg, context)
    if stype == StepType.ai_classify.value:
        return await _step_ai_classify(session, workflow, cfg, context)
    if stype == StepType.ai_extract.value:
        return await _step_ai_extract(session, workflow, cfg, context)
    if stype == StepType.ai_summarize.value:
        return await _step_ai_summarize(session, workflow, cfg, context)
    if stype == StepType.ai_sentiment.value:
        return await _step_ai_sentiment(session, workflow, cfg, context)
    if stype == StepType.ai_translate.value:
        return await _step_ai_translate(session, workflow, cfg, context)
    if stype == StepType.kb_query.value:
        return await _step_kb_query(session, workflow, cfg, context)
    if stype == StepType.agent_run.value:
        return await _step_agent_run(session, workflow, cfg, context)
    if stype == StepType.transform.value:
        return _step_transform(cfg, context)
    if stype == StepType.condition.value:
        return _step_condition(cfg, context, lead)
    if stype == StepType.notification.value:
        return _step_notification(workflow, cfg, context)
    if stype == StepType.webhook.value:
        return await _step_webhook(cfg, context)

    raise ValueError(f"Unknown step type: {stype}")


async def _pause_for_wait(
    session: AsyncSession,
    run: WorkflowRun,
    rstep: WorkflowRunStep,
    context: dict[str, Any],
    seconds: int,
) -> None:
    """Persist a durable wait. The scheduler resumes it; nothing sleeps here."""
    resume_at = _utcnow() + timedelta(seconds=seconds)
    rstep.status = RunStepStatus.running
    rstep.output = {
        "waiting": True,
        "seconds": seconds,
        "resume_at": resume_at.isoformat(),
        "reason": (
            f"Waiting {_describe_seconds(seconds)}. The run resumes at "
            f"{resume_at:%Y-%m-%d %H:%M} UTC."
        ),
    }
    run.status = RunStatus.running
    run.output = _safe_json(context)  # checkpoint for the resume
    await session.commit()


async def _claim_queued_run(session: AsyncSession, run_id: uuid.UUID) -> bool:
    """Move a queued run to running in one atomic update, so it executes once."""
    result = await session.execute(
        update(WorkflowRun)
        .where(WorkflowRun.id == run_id, WorkflowRun.status == RunStatus.queued)
        .values(status=RunStatus.running, started_at=_utcnow())
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return (cast("CursorResult[Any]", result).rowcount or 0) == 1


async def _claim_awaiting_approval(session: AsyncSession, run_id: uuid.UUID) -> bool:
    """Move a run waiting on approval to running in one atomic update. Only one caller wins.

    The row lock from this UPDATE is held until the caller's next commit. A concurrent
    claim waits for that commit, then re-checks its WHERE clause and matches nothing.
    """
    result = await session.execute(
        update(WorkflowRun)
        .where(
            WorkflowRun.id == run_id,
            WorkflowRun.status == RunStatus.awaiting_approval,
        )
        .values(status=RunStatus.running)
        .execution_options(synchronize_session=False)
    )
    return (cast("CursorResult[Any]", result).rowcount or 0) == 1


async def _skip_remaining(
    session: AsyncSession, steps: list[WorkflowRunStep], from_index: int, reason: str
) -> None:
    """Give every step that will not run a skipped row with the reason."""
    now = _utcnow()
    for rest in steps[from_index:]:
        if rest.status in (None, RunStepStatus.pending):
            rest.status = RunStepStatus.skipped
            rest.output = {"reason": reason}
            rest.finished_at = now
    await session.commit()


async def _load_lead(
    session: AsyncSession, workflow: Workflow, context: dict[str, Any]
) -> Optional[Lead]:
    stmt = lead_lookup_stmt(
        workflow.organization_id, context.get("lead_id"), context.get("conversation_id")
    )
    if stmt is None:
        return None
    return await session.scalar(stmt)


async def _attempt_step(
    session: AsyncSession,
    workflow: Workflow,
    rstep: WorkflowRunStep,
    cfg: dict[str, Any],
    context: dict[str, Any],
    lead: Optional[Lead],
) -> _Outcome:
    attempts = 1 + min(max(int(cfg.get("retry", 0) or 0), 0), _MAX_RETRIES)
    retry_delay = min(max(int(cfg.get("retry_delay", 2) or 0), 0), _MAX_RETRY_DELAY)
    last_exc: Optional[Exception] = None
    made = 0
    for attempt in range(attempts):
        made = attempt + 1
        try:
            output = await _run_step(session, workflow, rstep, context, lead)
            return _Outcome("completed", output={**(output or {}), "attempts": made})
        except StepSkipped as skip:
            return _Outcome(
                "skipped", reason=skip.reason, output={**skip.output, "attempts": made}
            )
        except Exception as exc:  # noqa: BLE001 - recorded per step
            last_exc = exc
            log.warning(
                "step %s attempt %d/%d failed: %s",
                rstep.name,
                attempt + 1,
                attempts,
                exc,
            )
            if _may_have_been_dispatched(exc):
                # The message may already be with the provider. Retrying could send it twice.
                log.warning(
                    "step %s not retried: the send may have been delivered", rstep.name
                )
                break
            if attempt < attempts - 1 and retry_delay:
                await asyncio.sleep(retry_delay)
    reason = str(last_exc)[:2000] if last_exc is not None else "Step failed."
    return _Outcome(
        "failed",
        reason=reason,
        output={
            **dict(getattr(last_exc, "output", None) or {}),
            "attempts": made,
        },
    )


def _may_have_been_dispatched(exc: Exception) -> bool:
    """True when a step's outbound send may already have left the server."""
    return bool((getattr(exc, "output", None) or {}).get("dispatched"))
