"""Weekly signup cohorts, retention and the activation funnel.

Built only from timestamps already recorded in the schema:

* A cohort is the set of organizations created in one calendar week
  (Monday-start, UTC). Organization creation is the recorded signup
  moment for a workspace; there is no separate signup-event table.
* Retention for week offset ``k`` is the share of the cohort that had
  at least one recorded conversation in that week. Conversation
  creation is the activity signal because it is timestamped per event.
  ``users.last_login_at`` only holds the latest sign-in, so weekly
  sign-in retention cannot be reconstructed honestly from it.
* The activation funnel counts, for organizations created in the
  window, how many reached each recorded stage and every earlier
  stage: organization created -> assistant created -> first
  conversation -> first lead. A conversation always references an
  assistant, but a lead can be captured without a conversation (for
  example a widget form), so the nested definition is stated in the
  response rather than presenting independent counts as a funnel.

Acquisition channel is not recorded anywhere in the schema (no UTM,
referral or source field on users or organizations), so no channel
funnel is offered; the response says so plainly instead of guessing.

Aggregate counts only: no names, emails, message text or other
customer content is selected. The window is bounded (at most
``MAX_WEEKS`` weekly cohorts) and activity is read as distinct
organization-days inside that window.
"""

from __future__ import annotations

import statistics
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.conversation import Conversation
from app.database.models.lead import Lead
from app.database.models.organization import Organization

DEFAULT_WEEKS = 12
MIN_WEEKS = 4
MAX_WEEKS = 26

ACTIVITY_SIGNAL = (
    "An organization counts as active in a week when at least one "
    "conversation was recorded for it in that week (UTC, Monday-start "
    "weeks). Sign-in retention is not shown: only each user's latest "
    "sign-in time is stored, so past weeks cannot be reconstructed."
)
ACQUISITION_CHANNEL_NOTE = (
    "Acquisition channel is not recorded at signup, so no channel "
    "funnel can be shown. The channel mix above is conversation "
    "channel, not where a customer came from."
)
FUNNEL_NOTE = (
    "Each stage counts organizations that reached it and every "
    "earlier stage, among organizations created in the window. A "
    "lead captured without a conversation therefore does not advance "
    "the funnel."
)


def _as_utc(value: datetime | str) -> datetime:
    if isinstance(value, str):
        # Aggregate MIN() can come back as text on some dialects.
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _pct(numerator: int, denominator: int) -> Optional[float]:
    if denominator <= 0:
        return None
    return round((numerator / denominator) * 100, 1)


async def _stage_orgs(session: AsyncSession, model: Any, org_ids: Any) -> set:
    """Organization ids (within the cohort set) having a live row of ``model``."""
    rows = (
        await session.execute(
            select(model.organization_id)
            .where(
                model.organization_id.in_(org_ids),
                model.deleted_at.is_(None),
            )
            .distinct()
        )
    ).all()
    return {row[0] for row in rows}


async def _first_at(session: AsyncSession, model: Any, org_ids: Any) -> dict:
    """Earliest live ``model`` creation time per organization in the cohort set."""
    rows = (
        await session.execute(
            select(model.organization_id, func.min(model.created_at))
            .where(
                model.organization_id.in_(org_ids),
                model.deleted_at.is_(None),
            )
            .group_by(model.organization_id)
        )
    ).all()
    return {row[0]: _as_utc(row[1]) for row in rows if row[1] is not None}


def _median_days(first_at: dict, created_at: dict, org_ids: set) -> Optional[float]:
    deltas = [
        (first_at[org_id] - created_at[org_id]).total_seconds() / 86400
        for org_id in org_ids
        if org_id in first_at and org_id in created_at
    ]
    # A first event recorded before its organization is a data
    # inconsistency, not a negative activation time; drop it.
    deltas = [d for d in deltas if d >= 0]
    if not deltas:
        return None
    return round(statistics.median(deltas), 1)


async def cohort_analytics(
    session: AsyncSession,
    *,
    weeks: int = DEFAULT_WEEKS,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Weekly organization cohorts with retention and activation funnel."""
    weeks = max(MIN_WEEKS, min(weeks, MAX_WEEKS))
    now = _as_utc(now) if now is not None else datetime.now(timezone.utc)
    current_week = _monday(now.date())
    first_week = current_week - timedelta(weeks=weeks - 1)
    window_start = datetime.combine(first_week, time.min, tzinfo=timezone.utc)

    cohort_rows = (
        await session.execute(
            select(Organization.id, Organization.created_at).where(
                Organization.created_at >= window_start,
                Organization.created_at <= now,
                Organization.deleted_at.is_(None),
            )
        )
    ).all()
    created_at = {row[0]: _as_utc(row[1]) for row in cohort_rows}
    cohort_of = {
        org_id: _monday(created.date()) for org_id, created in created_at.items()
    }
    signups: dict[date, int] = {}
    for week_start in cohort_of.values():
        signups[week_start] = signups.get(week_start, 0) + 1

    # Distinct organization-days with a recorded conversation, inside
    # the window, for cohort organizations only.
    cohort_ids = select(Organization.id).where(
        Organization.created_at >= window_start,
        Organization.created_at <= now,
        Organization.deleted_at.is_(None),
    )
    active: dict[date, dict[int, set]] = {}
    if created_at:
        # func.date is portable here: PostgreSQL returns a date,
        # SQLite returns an ISO date string; both are handled below.
        day = func.date(Conversation.created_at).label("day")
        activity_rows = (
            await session.execute(
                select(Conversation.organization_id, day)
                .where(
                    Conversation.organization_id.in_(cohort_ids),
                    Conversation.created_at >= window_start,
                    Conversation.created_at <= now,
                    Conversation.deleted_at.is_(None),
                )
                .group_by(Conversation.organization_id, day)
            )
        ).all()
        for org_id, activity_day in activity_rows:
            cohort_week = cohort_of.get(org_id)
            if cohort_week is None:
                continue
            if isinstance(activity_day, datetime):
                activity_day = activity_day.date()
            elif isinstance(activity_day, str):
                activity_day = date.fromisoformat(activity_day)
            offset = (_monday(activity_day) - cohort_week).days // 7
            if offset < 0:
                continue
            active.setdefault(cohort_week, {}).setdefault(offset, set()).add(org_id)

    cohorts = []
    for index in range(weeks):
        week_start = first_week + timedelta(weeks=index)
        cohort_signups = signups.get(week_start, 0)
        max_offset = (current_week - week_start).days // 7
        retention = []
        for offset in range(max_offset + 1):
            active_orgs = len(active.get(week_start, {}).get(offset, set()))
            retention.append(
                {
                    "week_offset": offset,
                    "active_organizations": active_orgs,
                    "pct": _pct(active_orgs, cohort_signups),
                    # The current week is still running; its cell is
                    # partial and must not be read as a full week.
                    "partial": week_start + timedelta(weeks=offset) == current_week,
                }
            )
        cohorts.append(
            {
                "week_start": week_start.isoformat(),
                "signups": cohort_signups,
                "retention": retention,
            }
        )

    # Activation funnel over the same cohort organizations.
    if created_at:
        with_agent = await _stage_orgs(session, Agent, cohort_ids)
        with_conversation = await _stage_orgs(session, Conversation, cohort_ids)
        with_lead = await _stage_orgs(session, Lead, cohort_ids)
        first_agent_at = await _first_at(session, Agent, cohort_ids)
        first_conversation_at = await _first_at(session, Conversation, cohort_ids)
    else:
        with_agent = with_conversation = with_lead = set()
        first_agent_at = first_conversation_at = {}

    all_orgs = set(created_at)
    stage_sets = [
        ("organization_created", "Organization created", all_orgs),
        ("assistant_created", "Assistant created", all_orgs & with_agent),
        (
            "first_conversation",
            "First conversation",
            all_orgs & with_agent & with_conversation,
        ),
        (
            "first_lead",
            "First lead",
            all_orgs & with_agent & with_conversation & with_lead,
        ),
    ]
    stages = []
    previous: Optional[int] = None
    for key, label, org_set in stage_sets:
        count = len(org_set)
        stages.append(
            {
                "key": key,
                "label": label,
                "organizations": count,
                "pct_of_signups": _pct(count, len(all_orgs)),
                "step_pct": (100.0 if previous is None else _pct(count, previous)),
            }
        )
        previous = count

    return {
        "generated_at": now.isoformat(),
        "weeks": weeks,
        "window_start": first_week.isoformat(),
        "current_week_start": current_week.isoformat(),
        "activity_signal": ACTIVITY_SIGNAL,
        "acquisition_channel": {
            "recorded": False,
            "note": ACQUISITION_CHANNEL_NOTE,
        },
        "cohorts": cohorts,
        "funnel": {
            "stages": stages,
            "median_days_to_first_assistant": _median_days(
                first_agent_at, created_at, stage_sets[1][2]
            ),
            "median_days_to_first_conversation": _median_days(
                first_conversation_at, created_at, stage_sets[2][2]
            ),
            "note": FUNNEL_NOTE,
        },
        "note": (
            "Free beta: small signup numbers make percentages move "
            "sharply, and the current week is partial."
            if created_at
            else "No organizations were created in this window yet, so "
            "there are no cohorts to retain. Free beta signups will "
            "appear here as they are recorded."
        ),
    }
