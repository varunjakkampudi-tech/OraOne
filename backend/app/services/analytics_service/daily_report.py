"""Daily results report for the business owner.

One plain-language roll-up for a single calendar day in the owner's
timezone (default Asia/Kolkata): conversations, messages answered,
qualified conversations, leads captured and questions that needed a
person, each compared with the previous day. Counts only — no visitor
names, contact details or message text ever leave this module, so the
report is safe to email or message to the owner as-is.

Everything is computed live and strictly scoped by ``organization_id``
(and optionally ``project_id``).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.conversation import Conversation, ConversationStatus
from app.database.models.escalation import Escalation, EscalationStatus
from app.database.models.lead import Lead
from app.database.models.message import Message, MessageSender
from app.services.analytics_service.common import _count

DEFAULT_TIMEZONE = "Asia/Kolkata"


def _resolve_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown timezone '{name}'.") from None


def day_window(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """UTC [start, end) bounds for one calendar day in ``tz``."""
    start = datetime.combine(day, time.min, tzinfo=tz)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(
        timezone.utc
    )


async def _day_counts(
    session: AsyncSession,
    org_id: uuid.UUID,
    start: datetime,
    end: datetime,
    project_id: uuid.UUID | None,
) -> dict[str, int]:
    conv_proj = [Conversation.project_id == project_id] if project_id else []
    lead_proj = [Lead.project_id == project_id] if project_id else []
    esc_proj = [Escalation.project_id == project_id] if project_id else []

    conversations = await _count(
        session,
        Conversation,
        Conversation.organization_id == org_id,
        Conversation.created_at >= start,
        Conversation.created_at < end,
        *conv_proj,
    )
    qualified = await _count(
        session,
        Conversation,
        Conversation.organization_id == org_id,
        Conversation.status == ConversationStatus.qualified,
        Conversation.created_at >= start,
        Conversation.created_at < end,
        *conv_proj,
    )
    leads = await _count(
        session,
        Lead,
        Lead.organization_id == org_id,
        Lead.created_at >= start,
        Lead.created_at < end,
        *lead_proj,
    )
    needs_person = await _count(
        session,
        Escalation,
        Escalation.organization_id == org_id,
        Escalation.created_at >= start,
        Escalation.created_at < end,
        *esc_proj,
    )
    # Messages are scoped via their conversation.
    msg_stmt = (
        select(func.count())
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.organization_id == org_id)
        .where(Message.created_at >= start)
        .where(Message.created_at < end)
    )
    answered_stmt = msg_stmt.where(Message.sender == MessageSender.agent)
    if project_id:
        msg_stmt = msg_stmt.where(Conversation.project_id == project_id)
        answered_stmt = answered_stmt.where(Conversation.project_id == project_id)
    messages = int(await session.scalar(msg_stmt) or 0)
    answered = int(await session.scalar(answered_stmt) or 0)

    return {
        "conversations": conversations,
        "messages": messages,
        "answers_sent": answered,
        "qualified_conversations": qualified,
        "leads_captured": leads,
        "needs_person": needs_person,
    }


def _summary_line(day: date, counts: dict[str, int]) -> str:
    """One honest sentence an owner can read in five seconds."""
    if counts["conversations"] == 0 and counts["leads_captured"] == 0:
        return f"No customer conversations on {day.isoformat()} yet."
    parts = [
        f"{counts['conversations']} conversation(s)",
        f"{counts['answers_sent']} answer(s) sent",
        f"{counts['leads_captured']} lead(s) captured",
    ]
    if counts["needs_person"]:
        parts.append(f"{counts['needs_person']} question(s) need a person")
    return f"On {day.isoformat()}: " + ", ".join(parts) + "."


async def daily_report(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    day: date | None = None,
    timezone_name: str = DEFAULT_TIMEZONE,
    project_id: uuid.UUID | None = None,
) -> dict:
    """Results for ``day`` (default: yesterday in ``timezone_name``).

    Raises ``ValueError`` for a future day (a report of zeroes would read
    as a real quiet day) and for implausibly old days, which also keeps
    extreme dates (``0001-01-01``, ``9999-12-31``) from overflowing the
    day-window arithmetic into a 500.
    """
    tz = _resolve_timezone(timezone_name)
    today = datetime.now(tz).date()
    if day is None:
        day = today - timedelta(days=1)
    if day > today:
        raise ValueError("Report date cannot be in the future.")
    if day < date(2000, 1, 1):
        raise ValueError("Report date is too far in the past.")
    start, end = day_window(day, tz)
    prev_start, prev_end = day_window(day - timedelta(days=1), tz)

    counts = await _day_counts(session, org_id, start, end, project_id)
    previous = await _day_counts(session, org_id, prev_start, prev_end, project_id)
    change = {k: counts[k] - previous[k] for k in counts}

    open_esc = [Escalation.project_id == project_id] if project_id else []
    open_needs_person = await _count(
        session,
        Escalation,
        Escalation.organization_id == org_id,
        Escalation.status != EscalationStatus.resolved,
        *open_esc,
    )

    return {
        "date": day.isoformat(),
        "timezone": timezone_name,
        "counts": counts,
        "previous_day": previous,
        "change_vs_previous_day": change,
        "open_needs_person": open_needs_person,
        "summary": _summary_line(day, counts),
    }
