"""Weekly cohort retention and activation funnel (Super Admin section 5).

The queries run for real against in-memory SQLite copies of the
organization, agent, conversation and lead tables behind the async
session interface. Retention is recorded-conversation activity per
week; acquisition channel is not recorded in the schema and must be
reported as such, never invented.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN202
    return "JSON"


from app.database.models.agent import Agent, AgentStatus, AgentType
from app.database.models.conversation import (
    Conversation,
    ConversationChannel,
    ConversationStatus,
)
from app.database.models.lead import Lead
from app.database.models.organization import Organization, OrgPlan
from app.services.platform_admin.cohorts import cohort_analytics

# Friday 1 January 2027; the current Monday-start week began 28 Dec 2026.
NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        for model in (Organization, Agent, Conversation, Lead):
            model.__table__.create(engine)
        self._session = Session(engine)
        self._session.add_all(rows)
        self._session.commit()
        self.info: dict = {}

    async def execute(self, stmt):
        return self._session.execute(stmt)

    async def scalar(self, stmt):
        return self._session.scalar(stmt)


def _at(day: int, month: int = 12, year: int = 2026) -> datetime:
    return datetime(year, month, day, 10, 0, tzinfo=timezone.utc)


def _org(created: datetime, *, deleted: bool = False) -> Organization:
    return Organization(
        id=uuid.uuid4(),
        name="Example Clinics",
        slug=f"org-{uuid.uuid4().hex[:8]}",
        plan=OrgPlan.free,
        owner_user_id=uuid.uuid4(),
        settings={},
        created_at=created,
        updated_at=created,
        deleted_at=created if deleted else None,
    )


def _agent(org: Organization, created: datetime) -> Agent:
    return Agent(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Front desk",
        type=AgentType.chat,
        status=AgentStatus.active,
        created_at=created,
        updated_at=created,
    )


def _conversation(
    org: Organization, agent: Agent, created: datetime, *, deleted: bool = False
) -> Conversation:
    return Conversation(
        id=uuid.uuid4(),
        organization_id=org.id,
        agent_id=agent.id,
        channel=ConversationChannel.chat,
        status=ConversationStatus.completed,
        started_at=created,
        extra={},
        tags=[],
        created_at=created,
        updated_at=created,
        deleted_at=created if deleted else None,
    )


def _lead(org: Organization, created: datetime) -> Lead:
    return Lead(
        id=uuid.uuid4(),
        organization_id=org.id,
        source="widget",
        extra={},
        created_at=created,
        updated_at=created,
    )


def _seeded() -> _SqliteBackedSession:
    # Cohort week of Monday 7 Dec 2026: two signups.
    org_a = _org(_at(7))
    agent_a = _agent(org_a, _at(8))
    org_b = _org(_at(9))
    agent_b = _agent(org_b, _at(9))
    # Current week signup, no assistant yet.
    org_c = _org(_at(30))
    # Created before the 4-week window: excluded even though it is
    # active inside the window.
    org_old = _org(_at(2, month=11))
    agent_old = _agent(org_old, _at(20))
    # Soft-deleted organization inside the window: excluded.
    org_deleted = _org(_at(8), deleted=True)
    return _SqliteBackedSession(
        [
            org_a,
            agent_a,
            _conversation(org_a, agent_a, _at(8)),  # week 0
            _conversation(org_a, agent_a, _at(15), deleted=True),  # week 1, deleted
            _conversation(org_a, agent_a, _at(22)),  # week 2
            _lead(org_a, _at(23)),
            org_b,
            agent_b,
            # Lead captured without a conversation: does not advance
            # the nested funnel past the conversation stage.
            _lead(org_b, _at(10)),
            org_c,
            org_old,
            agent_old,
            _conversation(org_old, agent_old, _at(21)),
            _lead(org_old, _at(21)),
            org_deleted,
        ]
    )


async def test_cohort_retention_counts_recorded_conversation_weeks():
    result = await cohort_analytics(_seeded(), weeks=4, now=NOW)

    assert result["weeks"] == 4
    assert result["window_start"] == "2026-12-07"
    assert result["current_week_start"] == "2026-12-28"
    assert [c["week_start"] for c in result["cohorts"]] == [
        "2026-12-07",
        "2026-12-14",
        "2026-12-21",
        "2026-12-28",
    ]

    first = result["cohorts"][0]
    assert first["signups"] == 2
    assert [
        (
            cell["week_offset"],
            cell["active_organizations"],
            cell["pct"],
            cell["partial"],
        )
        for cell in first["retention"]
    ] == [
        (0, 1, 50.0, False),
        (1, 0, 0.0, False),  # the only week-1 conversation is soft-deleted
        (2, 1, 50.0, False),
        (3, 0, 0.0, True),  # current week is partial
    ]

    # Empty cohort weeks are present with no percentage, not hidden.
    assert result["cohorts"][1]["signups"] == 0
    assert result["cohorts"][1]["retention"][0]["pct"] is None

    current = result["cohorts"][3]
    assert current["signups"] == 1
    assert current["retention"] == [
        {"week_offset": 0, "active_organizations": 0, "pct": 0.0, "partial": True}
    ]


async def test_activation_funnel_is_nested_with_median_times():
    result = await cohort_analytics(_seeded(), weeks=4, now=NOW)
    funnel = result["funnel"]

    assert [
        (
            stage["key"],
            stage["organizations"],
            stage["pct_of_signups"],
            stage["step_pct"],
        )
        for stage in funnel["stages"]
    ] == [
        ("organization_created", 3, 100.0, 100.0),
        ("assistant_created", 2, 66.7, 66.7),
        ("first_conversation", 1, 33.3, 50.0),
        # Org B's lead without a conversation does not count here.
        ("first_lead", 1, 33.3, 100.0),
    ]
    # Assistant: org A after 1 day, org B the same day.
    assert funnel["median_days_to_first_assistant"] == 0.5
    assert funnel["median_days_to_first_conversation"] == 1.0
    assert "every earlier stage" in funnel["note"]


async def test_empty_window_is_honest_and_channel_not_invented():
    result = await cohort_analytics(_SqliteBackedSession(), weeks=4, now=NOW)

    assert all(cohort["signups"] == 0 for cohort in result["cohorts"])
    assert [stage["organizations"] for stage in result["funnel"]["stages"]] == [
        0,
        0,
        0,
        0,
    ]
    assert result["funnel"]["stages"][0]["pct_of_signups"] is None
    assert result["funnel"]["median_days_to_first_assistant"] is None
    assert result["funnel"]["median_days_to_first_conversation"] is None
    assert "No organizations were created in this window yet" in result["note"]
    assert result["acquisition_channel"]["recorded"] is False
    assert "not recorded at signup" in result["acquisition_channel"]["note"]
    assert "latest" in result["activity_signal"]


async def test_weeks_are_bounded_and_no_customer_content_leaks():
    session = _seeded()
    assert (await cohort_analytics(session, weeks=100, now=NOW))["weeks"] == 26
    assert (await cohort_analytics(session, weeks=1, now=NOW))["weeks"] == 4

    result = await cohort_analytics(session, weeks=4, now=NOW)
    # Aggregate counts only: no organization name or id in the payload.
    assert "Example Clinics" not in str(result)


def test_cohort_route_is_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    matches = [
        r
        for r in router.routes
        if getattr(r, "path", "") == "/api/super-admin/analytics/cohorts"
        and "GET" in r.methods
    ]
    assert len(matches) == 1
    calls = [d.call for d in matches[0].dependant.dependencies]
    assert get_platform_admin in calls


async def test_cohort_route_audits_the_read():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import get_analytics_cohorts
    from app.database.models.user import UserRole
    from app.services import audit as audit_service

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    audit_service._PENDING.clear()
    result = await get_analytics_cohorts(weeks=4, admin=admin, db=_seeded())
    assert result["weeks"] == 4

    records = list(audit_service._PENDING)
    assert [(r["action"], r["resource"]) for r in records] == [
        ("read", "platform_analytics_cohorts")
    ]
    assert records[0]["user_id"] == str(ADMIN_ID)
    assert records[0]["meta"]["weeks"] == 4


def test_monday_bucketing():
    from app.services.platform_admin.cohorts import _monday

    assert _monday(NOW.date()).isoformat() == "2026-12-28"
    assert _monday((NOW + timedelta(days=2)).date()).isoformat() == "2026-12-28"
