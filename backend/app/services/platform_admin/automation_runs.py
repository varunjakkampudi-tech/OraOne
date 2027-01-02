"""Automation run drill-down for the Super Admin console (section 13).

Read-only operator view over the customer workflow store
(``workflow_runs`` / ``workflow_run_steps``): recent runs across every
organization, plus one run with its recorded step timeline. Reached
only through ``get_platform_admin`` (platform role re-checked
server-side, RLS service context stamped); the routes audit-log reads.

Run and step payloads (``input`` / ``output`` / ``config``) are
customer content and can carry integration settings, so they are never
returned here — the drill-down shows identity, status, timing, step
counts and the recorded error text (truncated) only. Pausing a
customer workflow from admin is deliberately not offered: what a
pause should do to queued and running runs is an owner decision, so
this slice stays read-only and the checklist keeps that gap open.

An unreadable store is reported as unavailable, never as an empty
list of runs that were not actually read.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.organization import Organization
from app.database.models.workflow import Workflow, WorkflowRun, WorkflowRunStep
from app.services.platform_admin.common import _enum_val, _now, log

RUN_STATUSES = (
    "queued",
    "running",
    "awaiting_approval",
    "completed",
    "failed",
    "cancelled",
)

#: Recorded error text is shown truncated; the full text stays with
#: the owning organization's own run view.
ERROR_TEXT_LIMIT = 500

#: Step rows returned for one run; truncation is stated, not silent.
RUN_STEP_LIMIT = 200

_NOTE = (
    "Recorded workflow runs across every organization, newest first. "
    "Run and step inputs, outputs and step configuration are customer "
    "content and are not shown in the admin console; error text is "
    "truncated. This view is read-only — pausing a customer workflow "
    "from admin is not offered."
)


class AutomationRunUnavailable(Exception):
    """The workflow store could not be read for a run detail request."""


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    aware = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return aware.isoformat()


def _duration_seconds(
    started_at: Optional[datetime], finished_at: Optional[datetime]
) -> Optional[float]:
    """Recorded duration, or ``None`` when it was not fully recorded.

    A missing start or finish (queued, still running, or an older row)
    has no honest duration; a finish before its start is inconsistent
    recorded data and is reported as unknown rather than negative.
    """
    if started_at is None or finished_at is None:
        return None
    seconds = (finished_at - started_at).total_seconds()
    if seconds < 0:
        return None
    return round(seconds, 3)


def _error_text(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    if len(value) <= ERROR_TEXT_LIMIT:
        return value
    return value[:ERROR_TEXT_LIMIT].rstrip() + "…"


def _run_dict(
    run: WorkflowRun,
    workflow: Workflow,
    organization_name: Optional[str],
) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "workflow_id": str(run.workflow_id),
        "workflow_name": workflow.name,
        "workflow_status": _enum_val(workflow.status),
        "workflow_deleted": workflow.deleted_at is not None,
        "organization_id": str(run.organization_id),
        "organization_name": organization_name,
        "status": _enum_val(run.status),
        "trigger": _enum_val(run.trigger),
        "steps_total": int(run.steps_total or 0),
        "steps_completed": int(run.steps_completed or 0),
        "error_message": _error_text(run.error_message),
        "created_at": _iso(run.created_at),
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
        "duration_seconds": _duration_seconds(run.started_at, run.finished_at),
    }


def _run_query():
    return (
        select(WorkflowRun, Workflow, Organization.name)
        .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
        .join(Organization, Organization.id == WorkflowRun.organization_id)
    )


async def list_automation_runs(
    session: AsyncSession,
    *,
    status_filter: Optional[str] = None,
    limit: int = 25,
    offset: int = 0,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """One page of recorded runs, newest first, with status counts.

    ``counts_by_status`` covers every recorded run (not just the page
    or the filter) so the operator sees the whole store's shape. When
    the store cannot be read, ``available`` is false and the totals are
    ``None`` — an unreadable store is not an empty one.
    """
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))
    generated_at = _iso(now or _now())
    try:
        counts = (
            await session.execute(
                select(
                    cast(WorkflowRun.status, String),
                    func.count(WorkflowRun.id),
                ).group_by(cast(WorkflowRun.status, String))
            )
        ).all()
        filtered = _run_query()
        if status_filter:
            filtered = filtered.where(cast(WorkflowRun.status, String) == status_filter)
        total = await session.scalar(
            select(func.count()).select_from(filtered.subquery())
        )
        rows = (
            await session.execute(
                filtered.order_by(WorkflowRun.created_at.desc(), WorkflowRun.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    except Exception as e:
        log.warning("automation runs list failed: %s", type(e).__name__)
        return {
            "available": False,
            "generated_at": generated_at,
            "items": [],
            "total": None,
            "limit": limit,
            "offset": offset,
            "counts_by_status": [],
            "note": "Workflow runs could not be read just now, so no run "
            "list is shown. This is an unreadable store, not evidence "
            "that no runs exist.",
        }
    by_status = {str(row[0]): int(row[1] or 0) for row in counts}
    return {
        "available": True,
        "generated_at": generated_at,
        "items": [_run_dict(row[0], row[1], row[2]) for row in rows],
        "total": int(total or 0),
        "limit": limit,
        "offset": offset,
        "counts_by_status": [
            {"key": status, "count": by_status[status]}
            for status in RUN_STATUSES
            if status in by_status
        ]
        + [
            {"key": key, "count": count}
            for key, count in sorted(by_status.items())
            if key not in RUN_STATUSES
        ],
        "note": _NOTE,
    }


async def get_automation_run(
    session: AsyncSession,
    run_id: uuid.UUID,
    *,
    now: Optional[datetime] = None,
) -> Optional[dict[str, Any]]:
    """One recorded run with its step timeline, or ``None`` if absent.

    Raises :class:`AutomationRunUnavailable` when the store cannot be
    read, so the route can answer honestly instead of a false 404.
    Step rows are capped at :data:`RUN_STEP_LIMIT` with the recorded
    total and truncation stated.
    """
    try:
        row = (
            await session.execute(_run_query().where(WorkflowRun.id == run_id))
        ).first()
        if row is None:
            return None
        steps_recorded = await session.scalar(
            select(func.count(WorkflowRunStep.id)).where(
                WorkflowRunStep.run_id == run_id
            )
        )
        step_rows = (
            (
                await session.execute(
                    select(WorkflowRunStep)
                    .where(WorkflowRunStep.run_id == run_id)
                    .order_by(
                        WorkflowRunStep.order_index,
                        WorkflowRunStep.created_at,
                        WorkflowRunStep.id,
                    )
                    .limit(RUN_STEP_LIMIT)
                )
            )
            .scalars()
            .all()
        )
    except Exception as e:
        log.warning("automation run detail failed: %s", type(e).__name__)
        raise AutomationRunUnavailable from e
    recorded = int(steps_recorded or 0)
    steps = [
        {
            "id": str(step.id),
            "order_index": int(step.order_index or 0),
            "type": _enum_val(step.type),
            "name": step.name,
            "status": _enum_val(step.status),
            "error_message": _error_text(step.error_message),
            "started_at": _iso(step.started_at),
            "finished_at": _iso(step.finished_at),
            "duration_seconds": _duration_seconds(step.started_at, step.finished_at),
        }
        for step in step_rows
    ]
    return {
        "generated_at": _iso(now or _now()),
        "run": _run_dict(row[0], row[1], row[2]),
        "steps": steps,
        "steps_recorded": recorded,
        "steps_truncated": recorded > len(steps),
        "note": _NOTE,
    }
