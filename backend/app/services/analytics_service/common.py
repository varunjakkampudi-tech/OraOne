"""Shared helpers and pricing for the analytics-service package.

Import from ``app.services.analytics_service`` unless you are working
inside the package.

Organization analytics aggregation (Phase 12, Module 6).

Read-only, org-scoped roll-ups across the Postgres system-of-record:
totals, daily time-series and categorical breakdowns. Everything is
computed live (no materialised table) and scoped strictly by
``organization_id``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from collections.abc import Awaitable, Callable
from typing import Any, Optional

from sqlalchemy import Date, Float, case, cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.analytics import AnswerFeedback
from app.database.models.conversation import (
    Conversation,
    ConversationChannel,
    ConversationStatus,
)
from app.database.models.document import Document
from app.database.models.document_chunk import DocumentChunk
from app.database.models.integration import Integration
from app.database.models.knowledge_base import KnowledgeBase
from app.database.models.message import Message, MessageSender
from app.database.models.organization_member import MemberStatus, OrganizationMember
from app.database.models.project import Project
from app.database.models.sync_job import SyncJob
from app.database.models.website import Website
from app.database.models.widget import Widget
from app.database.models.widget_event import WidgetEvent
from app.database.models.widget_session import WidgetSession
from app.database.models.workflow import RunStatus, Workflow, WorkflowRun

__all__ = [
    "uuid",
    "date",
    "datetime",
    "timedelta",
    "timezone",
    "Awaitable",
    "Callable",
    "Any",
    "Optional",
    "Date",
    "Float",
    "case",
    "cast",
    "func",
    "select",
    "text",
    "AsyncSession",
    "Agent",
    "AnswerFeedback",
    "Conversation",
    "ConversationChannel",
    "ConversationStatus",
    "Document",
    "DocumentChunk",
    "Integration",
    "KnowledgeBase",
    "Message",
    "MessageSender",
    "MemberStatus",
    "OrganizationMember",
    "Project",
    "SyncJob",
    "Website",
    "Widget",
    "WidgetEvent",
    "WidgetSession",
    "RunStatus",
    "Workflow",
    "WorkflowRun",
    "MAX_DAYS",
    "DEFAULT_DAYS",
    "_now",
    "_clamp_days",
    "_count",
    "_fill_series",
    "_daily_counts",
    "_grouped",
    "MODEL_PRICING",
    "HUMAN_COST_PER_CONVERSATION",
    "_price_for",
    "_window",
    "_token_sum",
    "_feedback_counts",
]

MAX_DAYS = 90
DEFAULT_DAYS = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clamp_days(days: int) -> int:
    if days < 1:
        return 1
    return min(days, MAX_DAYS)


async def _count(session: AsyncSession, model, *conditions) -> int:
    stmt = select(func.count()).select_from(model)
    for c in conditions:
        stmt = stmt.where(c)
    if hasattr(model, "deleted_at"):
        stmt = stmt.where(model.deleted_at.is_(None))
    return int(await session.scalar(stmt) or 0)


def _fill_series(rows: list[tuple[date, int]], start: date, end: date) -> list[dict]:
    """Turn sparse (day, count) rows into a dense, zero-filled series."""
    have = {r[0]: int(r[1]) for r in rows}
    out: list[dict] = []
    cursor = start
    while cursor <= end:
        out.append({"date": cursor.isoformat(), "count": have.get(cursor, 0)})
        cursor += timedelta(days=1)
    return out


async def _daily_counts(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    table,
    date_col,
    since: datetime,
    extra_join=None,
    org_col=None,
    extra_condition=None,
) -> list[tuple[date, int]]:
    day = cast(date_col, Date).label("day")
    stmt = select(day, func.count()).where(date_col >= since)
    if extra_join is not None:
        stmt = stmt.select_from(table).join(*extra_join)
    if org_col is not None:
        stmt = stmt.where(org_col == org_id)
    if extra_condition is not None:
        stmt = stmt.where(extra_condition)
    stmt = stmt.group_by(day).order_by(day)
    result = await session.execute(stmt)
    return [(r[0], r[1]) for r in result.all()]


async def _grouped(session: AsyncSession, col, *conditions) -> dict[str, int]:
    stmt = select(col, func.count()).group_by(col)
    for c in conditions:
        stmt = stmt.where(c)
    result = await session.execute(stmt)
    out: dict[str, int] = {}
    for value, count in result.all():
        key = value.value if hasattr(value, "value") else str(value)
        out[key] = int(count)
    return out


# ─────────────────────────────────────────────────────────────────────────────
# R8 — Analytics & Observability modules
# ─────────────────────────────────────────────────────────────────────────────

# Blended price per 1K tokens (USD). Tunable; used for cost estimation only.
MODEL_PRICING: dict[str, float] = {
    "openai/gpt-5.5": 0.0113,
    "anthropic/claude-sonnet-4": 0.0090,
    "google/gemini-2.5-pro": 0.0056,
    "google/gemini-2.5-flash": 0.0014,
    "default": 0.0015,
}
# Estimated fully-loaded cost of a human-handled conversation (for ROI/savings).
HUMAN_COST_PER_CONVERSATION = 4.0


def _price_for(model: str | None) -> float:
    if not model:
        return MODEL_PRICING["default"]
    return MODEL_PRICING.get(model, MODEL_PRICING["default"])


def _window(days: int) -> tuple[datetime, date, date]:
    now = _now()
    since = now - timedelta(days=days - 1)
    return since, since.date(), now.date()


async def _token_sum(
    session: AsyncSession, org_id: uuid.UUID, *, since: datetime | None = None
) -> int:
    stmt = (
        select(func.coalesce(func.sum(Message.token_count), 0))
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.organization_id == org_id)
    )
    if since is not None:
        stmt = stmt.where(Message.created_at >= since)
    return int(await session.scalar(stmt) or 0)


async def _feedback_counts(
    session: AsyncSession, org_id: uuid.UUID
) -> dict[str, float]:
    up = await _count(
        session,
        AnswerFeedback,
        AnswerFeedback.organization_id == org_id,
        AnswerFeedback.rating > 0,
    )
    down = await _count(
        session,
        AnswerFeedback,
        AnswerFeedback.organization_id == org_id,
        AnswerFeedback.rating < 0,
    )
    total = up + down
    result: dict[str, float] = {
        "positive": up,
        "negative": down,
        "total": total,
        "satisfaction_rate": round((up / total) * 100, 1) if total else 0.0,
    }
    return result
