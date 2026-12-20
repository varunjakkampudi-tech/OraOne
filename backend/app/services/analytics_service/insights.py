"""Insights, user/team analytics and the executive summary."""

from __future__ import annotations

from app.services.analytics_service.common import (
    Any,
    AsyncSession,
    Awaitable,
    Callable,
    Conversation,
    DEFAULT_DAYS,
    Float,
    HUMAN_COST_PER_CONVERSATION,
    MemberStatus,
    Message,
    MessageSender,
    OrganizationMember,
    _clamp_days,
    _count,
    _feedback_counts,
    _grouped,
    _now,
    _window,
    cast,
    func,
    select,
    uuid,
)
from app.services.analytics_service.overview import (
    org_overview,
)
from app.services.analytics_service.product import (
    agent_analytics,
    chat_analytics,
    knowledge_analytics,
    rag_analytics,
    widget_analytics,
)
from app.services.analytics_service.operations import (
    cost_analytics,
    integration_analytics,
    workflow_analytics,
)


async def insights_analytics(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    """Question-level insights: top questions, unanswered rate and the
    knowledge gaps (questions asked in conversations the AI could not
    confidently ground in the knowledge base)."""
    days = _clamp_days(days)
    since, _start, _end = _window(days)

    norm = func.nullif(func.trim(Message.message), "")
    grounded_txt = Message.metadata_["grounded"].astext
    confidence = cast(Message.metadata_["confidence"].astext, Float)

    # ── Top customer questions in the window ─────────────────────────
    q_stmt = (
        select(norm.label("q"), func.count().label("n"))
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Conversation.organization_id == org_id,
            Message.sender == MessageSender.customer,
            Message.created_at >= since,
            norm.isnot(None),
        )
        .group_by(norm)
        .order_by(func.count().desc(), norm)
        .limit(15)
    )
    top_questions = [
        {"question": q, "count": int(n)}
        for q, n in (await session.execute(q_stmt)).all()
    ]

    # ── Answer health (agent messages in the window) ─────────────────
    base = (
        select(func.count())
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Conversation.organization_id == org_id,
            Message.sender == MessageSender.agent,
            Message.created_at >= since,
        )
    )
    answers = int(await session.scalar(base) or 0)
    grounded = int(await session.scalar(base.where(grounded_txt == "true")) or 0)
    low_conf = int(await session.scalar(base.where(confidence < 0.4)) or 0)
    ungrounded = max(answers - grounded, 0)

    # ── Knowledge gaps: questions asked in conversations that produced
    # at least one ungrounded answer ─────────────────────────────────
    gap_convs = (
        select(Message.conversation_id)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Conversation.organization_id == org_id,
            Message.sender == MessageSender.agent,
            Message.created_at >= since,
            grounded_txt != "true",
        )
        .group_by(Message.conversation_id)
        .subquery()
    )
    gaps_stmt = (
        select(norm.label("q"), func.count().label("n"))
        .select_from(Message)
        .where(
            Message.sender == MessageSender.customer,
            Message.conversation_id.in_(select(gap_convs.c.conversation_id)),
            norm.isnot(None),
        )
        .group_by(norm)
        .order_by(func.count().desc(), norm)
        .limit(10)
    )
    knowledge_gaps = [
        {"question": q, "count": int(n)}
        for q, n in (await session.execute(gaps_stmt)).all()
    ]

    feedback = await _feedback_counts(session, org_id)
    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {
            "answers": answers,
            "grounded_answers": grounded,
            "unanswered": ungrounded,
            "low_confidence": low_conf,
            "grounded_rate": round((grounded / answers) * 100, 1) if answers else 0.0,
            "unanswered_rate": round((ungrounded / answers) * 100, 1)
            if answers
            else 0.0,
        },
        "top_questions": top_questions,
        "knowledge_gaps": knowledge_gaps,
        "feedback": feedback,
    }


async def user_team_analytics(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    days = _clamp_days(days)
    members = await _count(
        session,
        OrganizationMember,
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == MemberStatus.active,
    )
    by_role = await _grouped(
        session,
        OrganizationMember.role,
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == MemberStatus.active,
    )
    active_users = int(
        await session.scalar(
            select(func.count(func.distinct(Conversation.user_id))).where(
                Conversation.organization_id == org_id, Conversation.user_id.isnot(None)
            )
        )
        or 0
    )
    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {"members": members, "active_users": active_users},
        "breakdowns": {"by_role": by_role},
    }


async def executive_summary(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    days = _clamp_days(days)
    overview = await org_overview(session, org_id, days)
    cost = await cost_analytics(session, org_id, days)
    feedback = await _feedback_counts(session, org_id)

    conversations = overview["totals"]["conversations"]
    workflow_runs = overview["totals"]["workflow_runs"]
    automated_interactions = conversations + workflow_runs
    ai_cost = cost["totals"]["total_cost"]
    human_equiv_cost = round(conversations * HUMAN_COST_PER_CONVERSATION, 2)
    estimated_savings = round(max(human_equiv_cost - ai_cost, 0.0), 2)
    roi = round((estimated_savings / ai_cost), 1) if ai_cost else None

    return {
        "range_days": days,
        "generated_at": _now(),
        "kpis": {
            "conversations": conversations,
            "messages": overview["totals"]["messages"],
            "members": overview["totals"]["members"],
            "automated_interactions": automated_interactions,
            "conversion_rate": overview["totals"]["conversion_rate"],
            "satisfaction_rate": feedback["satisfaction_rate"],
            "ai_cost": ai_cost,
            "human_equivalent_cost": human_equiv_cost,
            "estimated_savings": estimated_savings,
            "roi_multiple": roi,
        },
        "series": {
            "conversations": overview["series"]["conversations"],
            "cost": cost["series"]["cost"],
        },
        "breakdowns": {
            "conversations_by_channel": overview["breakdowns"][
                "conversations_by_channel"
            ],
            "cost_by_model": cost["breakdowns"]["by_model"],
        },
        "top_agents": overview["top_agents"],
    }


# Module dispatch table consumed by the API layer (/api/analytics/{module},
# /api/v1/analytics/{module}). Entries share the (session, org_id, days)
# shape; "agents" additionally accepts agent_id/project_id keywords, hence
# the open Callable signature.
MODULE_FUNCTIONS: dict[str, Callable[..., Awaitable[dict[str, Any]]]] = {
    "chat": chat_analytics,
    "conversations": chat_analytics,
    "agents": agent_analytics,
    "knowledge": knowledge_analytics,
    "rag": rag_analytics,
    "widget": widget_analytics,
    "widgets": widget_analytics,
    "workflows": workflow_analytics,
    "integrations": integration_analytics,
    "cost": cost_analytics,
    "insights": insights_analytics,
    "questions": insights_analytics,
    "users": user_team_analytics,
    "team": user_team_analytics,
    "executive": executive_summary,
}
