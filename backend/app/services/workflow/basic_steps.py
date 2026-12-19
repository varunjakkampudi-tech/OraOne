"""Non-AI workflow steps that need no outbound channel: transform,
condition, notification (log sink) and create_task.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import Task, TaskStatus
from app.database.models.lead import Lead
from app.database.models.workflow import Workflow
from app.services.workflow.common import (
    _MAX_OUTPUT_CHARS,
    StepFailed,
    _as_float,
    _render,
    _render_context,
    _utcnow,
)

log = logging.getLogger("app.workflow")


def _step_transform(cfg: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    template = str(cfg.get("template", ""))
    rendered = _render(template, context)[:_MAX_OUTPUT_CHARS]
    out_var = str(cfg.get("output_var") or "transform_output")
    context[out_var] = rendered
    return {"output_var": out_var, "value": rendered}


def _step_condition(
    cfg: dict[str, Any], context: dict[str, Any], lead: Optional[Lead] = None
) -> dict[str, Any]:
    view = _render_context(context, lead)
    left = _render(str(cfg.get("left", "")), view)
    right = _render(str(cfg.get("right", "")), view)
    op = str(cfg.get("op", "contains")).lower()

    if op in ("eq", "=="):
        ok = left == right
    elif op in ("ne", "!="):
        ok = left != right
    elif op == "contains":
        ok = right.lower() in left.lower()
    elif op == "not_contains":
        ok = right.lower() not in left.lower()
    elif op in ("gt", ">"):
        ok = _as_float(left) > _as_float(right)
    elif op in ("lt", "<"):
        ok = _as_float(left) < _as_float(right)
    elif op in ("nonempty", "truthy"):
        ok = bool(left.strip())
    else:
        raise ValueError(f"Unknown condition op: {op}")

    # When the predicate fails we stop the run (successfully) unless the
    # author asked to keep going.
    stop = (not ok) and bool(cfg.get("stop_on_false", True))
    outcome = "met" if ok else "not met"
    return {
        "passed": ok,
        "reason": f"Condition {outcome}: compared '{left}' with '{right}' using {op}.",
        "_stop": stop,
        "op": op,
        "left": left,
        "right": right,
    }


def _step_notification(
    workflow: Workflow, cfg: dict[str, Any], context: dict[str, Any]
) -> dict[str, Any]:
    channel = str(cfg.get("channel", "log"))
    message = _render(str(cfg.get("message", "")), context)[:_MAX_OUTPUT_CHARS]
    log.info(
        "WORKFLOW NOTIFY org=%s channel=%s :: %s",
        workflow.organization_id,
        channel,
        message,
    )
    # Log-only sink: nothing reaches a person, so the output says so.
    return {
        "channel": channel,
        "message": message,
        "text": message,
        "delivered": False,
        "reason": "Written to the server log only. No notification channel is configured.",
    }


async def _step_create_task(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
    lead: Optional[Lead],
) -> dict[str, Any]:
    view = _render_context(context, lead)
    title = _render(str(cfg.get("title", "")), view).strip()
    if not title:
        raise StepFailed("The create_task step needs a title.")
    description = _render(str(cfg.get("description", "")), view).strip() or None
    due_at = None
    if cfg.get("due_in_hours") not in (None, ""):
        try:
            hours = int(cfg["due_in_hours"])
        except (TypeError, ValueError) as exc:
            raise StepFailed("due_in_hours must be a whole number.") from exc
        if not 0 <= hours <= 24 * 365:
            raise StepFailed("due_in_hours must be between 0 and 8760.")
        due_at = _utcnow() + timedelta(hours=hours)
    task = Task(
        organization_id=workflow.organization_id,
        title=title[:255],
        description=description,
        status=TaskStatus.OPEN,
        created_by_user_id=workflow.created_by,
        resource_type="lead" if lead is not None else None,
        resource_id=str(lead.id) if lead is not None else None,
        due_at=due_at,
    )
    session.add(task)
    await session.flush()
    return {
        "task_id": str(task.id),
        "title": task.title,
        "reason": f"Created task '{task.title}'.",
    }
