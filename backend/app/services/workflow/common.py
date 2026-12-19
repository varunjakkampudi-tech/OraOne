"""Shared helpers, constants and step outcomes for the workflow engine.

Everything here is dependency-light: pure rendering/validation helpers plus
the clock and session-maker accessors the runner and scheduler share.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.database.models.lead import Lead
from app.database.models.workflow import StepType, WorkflowRunStep
from app.database.session import AsyncSessionLocal, init_engine

log = logging.getLogger("app.workflow")

_MAX_OUTPUT_CHARS = 20_000


_MAX_RETRIES = 5


_MAX_RETRY_DELAY = 30


_TEMPLATE_RE = re.compile(r"{{\s*([a-zA-Z0-9_.]+)\s*}}")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _maker():
    if AsyncSessionLocal is None:
        init_engine()
    from app.database.session import AsyncSessionLocal as Maker

    return Maker


# Durable waits may span days, but a single wait is bounded.
_MAX_WAIT_SECONDS = 30 * 86400


# Steps whose authored type has no stored enum value. They are saved as an
# existing StepType plus ``config.action`` (see normalise_step_type).
ACTION_STEP_TYPES: dict[str, tuple[StepType, Optional[str]]] = {
    "wait": (StepType.delay, None),
    "send_message": (StepType.notification, "send_message"),
    "create_task": (StepType.transform, "create_task"),
}


def _needs_lead(stype: str, cfg: dict[str, Any]) -> bool:
    """Condition, send_message and create_task read the lead; the rest do not."""
    if stype == StepType.condition.value:
        return True
    return cfg.get("action") in ("send_message", "create_task")


class StepSkipped(Exception):
    """A step decided not to act, for example because consent does not allow a send."""

    def __init__(self, reason: str, output: Optional[dict[str, Any]] = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.output = output or {}


class StepFailed(Exception):
    """A step could not do its work. The message is shown to the user as the reason."""

    def __init__(self, reason: str, output: Optional[dict[str, Any]] = None) -> None:
        super().__init__(reason)
        self.output = output or {}


@dataclass
class _Outcome:
    status: str  # completed | skipped | failed
    reason: str = ""
    output: dict[str, Any] = field(default_factory=dict)


def normalise_step_type(
    declared: str, config: dict[str, Any]
) -> tuple[StepType, dict[str, Any]]:
    """Map an authored step type to the stored StepType and config.

    Raises ValueError for an unknown type.
    """
    if declared in ACTION_STEP_TYPES:
        stored, action = ACTION_STEP_TYPES[declared]
        cfg = dict(config or {})
        if action:
            cfg["action"] = action
        return stored, cfg
    try:
        return StepType(declared), dict(config or {})
    except ValueError:
        raise ValueError(f"Unknown step type '{declared}'.") from None


def _type_value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


def lead_lookup_stmt(
    organization_id: uuid.UUID, lead_id: Any, conversation_id: Any
) -> Optional[Any]:
    """Select the lead a run is about, scoped to the workflow's organization."""
    stmt = select(Lead).where(
        Lead.organization_id == organization_id, Lead.deleted_at.is_(None)
    )
    try:
        if lead_id:
            return stmt.where(Lead.id == uuid.UUID(str(lead_id))).limit(1)
        if conversation_id:
            return (
                stmt.where(Lead.conversation_id == uuid.UUID(str(conversation_id)))
                .order_by(Lead.created_at.desc())
                .limit(1)
            )
    except ValueError:
        return None
    return None


def _lead_view(lead: Lead) -> dict[str, Any]:
    def plain(value: Any) -> Any:
        return value.value if hasattr(value, "value") else value

    return {
        "name": lead.name or "",
        "email": lead.email or "",
        "phone": lead.phone or "",
        "company": lead.company or "",
        "intent": lead.intent or "",
        "source": lead.source or "",
        "status": plain(lead.status) or "",
        "temperature": plain(lead.temperature) or "",
        "score": lead.score if lead.score is not None else "",
    }


def _render_context(context: dict[str, Any], lead: Optional[Lead]) -> dict[str, Any]:
    view = dict(context)
    if lead is not None:
        view["lead"] = _lead_view(lead)
    return view


def _wait_seconds(cfg: dict[str, Any]) -> int:
    try:
        total = (
            int(cfg.get("seconds") or 0)
            + 60 * int(cfg.get("minutes") or 0)
            + 3600 * int(cfg.get("hours") or 0)
            + 86400 * int(cfg.get("days") or 0)
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "A wait step needs whole numbers for seconds, minutes, hours or days."
        ) from exc
    if total < 0:
        raise ValueError("A wait step cannot be negative.")
    if total > _MAX_WAIT_SECONDS:
        raise ValueError("A wait step can be at most 30 days.")
    return total


def _describe_seconds(seconds: int) -> str:
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size and seconds % size == 0:
            count = seconds // size
            return f"{count} {unit}{'' if count == 1 else 's'}"
    return f"{seconds} second{'' if seconds == 1 else 's'}"


def _wait_is_due(step: WorkflowRunStep, now: datetime) -> bool:
    out = step.output or {}
    if not out.get("waiting"):
        return False
    try:
        resume_at = datetime.fromisoformat(str(out.get("resume_at")))
    except ValueError:
        return False
    if resume_at.tzinfo is None:
        resume_at = resume_at.replace(tzinfo=timezone.utc)
    return resume_at <= now


def _render(template: str, context: dict[str, Any]) -> str:
    """Substitute ``{{var}}`` tokens from ``context`` (supports dotted keys)."""

    def repl(m: "re.Match[str]") -> str:
        key = m.group(1)
        val: Any = context
        for part in key.split("."):
            if isinstance(val, dict) and part in val:
                val = val[part]
            else:
                return m.group(0)
        return str(val)

    return _TEMPLATE_RE.sub(repl, template or "")


def _as_float(s: str) -> float:
    try:
        return float(str(s).strip())
    except (TypeError, ValueError):
        return 0.0


def _safe_json(value: Any) -> dict[str, Any]:
    """Coerce a context/result into a JSON-serialisable dict."""
    if not isinstance(value, dict):
        return {"value": str(value)}
    out: dict[str, Any] = {}
    for k, v in value.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
        elif isinstance(v, (list, dict)):
            out[k] = v
        else:
            out[k] = str(v)
    return out
