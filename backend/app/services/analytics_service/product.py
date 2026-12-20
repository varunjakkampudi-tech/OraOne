"""Chat, agent, knowledge, RAG and widget analytics."""

from __future__ import annotations

from app.services.analytics_service.common import (
    Agent,
    AsyncSession,
    Conversation,
    ConversationChannel,
    ConversationStatus,
    DEFAULT_DAYS,
    Document,
    DocumentChunk,
    KnowledgeBase,
    Message,
    MessageSender,
    Optional,
    Website,
    Widget,
    WidgetEvent,
    WidgetSession,
    _clamp_days,
    _count,
    _daily_counts,
    _feedback_counts,
    _fill_series,
    _grouped,
    _now,
    _window,
    case,
    func,
    select,
    timedelta,
    uuid,
)


async def chat_analytics(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    days = _clamp_days(days)
    since, start_day, end_day = _window(days)

    conversations = await _count(
        session, Conversation, Conversation.organization_id == org_id
    )
    messages = int(
        await session.scalar(
            select(func.count())
            .select_from(Message)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(Conversation.organization_id == org_id)
        )
        or 0
    )
    by_channel = await _grouped(
        session,
        Conversation.channel,
        Conversation.organization_id == org_id,
        Conversation.deleted_at.is_(None),
    )
    by_status = await _grouped(
        session,
        Conversation.status,
        Conversation.organization_id == org_id,
        Conversation.deleted_at.is_(None),
    )
    conv_rows = await _daily_counts(
        session,
        org_id,
        table=Conversation,
        date_col=Conversation.created_at,
        since=since,
        org_col=Conversation.organization_id,
    )
    msg_rows = await _daily_counts(
        session,
        org_id,
        table=Message,
        date_col=Message.created_at,
        since=since,
        extra_join=(Conversation, Message.conversation_id == Conversation.id),
        org_col=Conversation.organization_id,
    )
    feedback = await _feedback_counts(session, org_id)
    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {
            "conversations": conversations,
            "messages": messages,
            "avg_messages_per_conversation": round(messages / conversations, 1)
            if conversations
            else 0.0,
        },
        "series": {
            "conversations": _fill_series(conv_rows, start_day, end_day),
            "messages": _fill_series(msg_rows, start_day, end_day),
        },
        "breakdowns": {
            "by_channel": {
                c.value: by_channel.get(c.value, 0) for c in ConversationChannel
            },
            "by_status": by_status,
        },
        "feedback": feedback,
    }


async def agent_analytics(
    session: AsyncSession,
    org_id: uuid.UUID,
    days: int = DEFAULT_DAYS,
    *,
    agent_id: Optional[uuid.UUID] = None,
    project_id: Optional[uuid.UUID] = None,
) -> dict:
    days = _clamp_days(days)
    agent_filters = [Agent.organization_id == org_id, Agent.deleted_at.is_(None)]
    if project_id is not None:
        agent_filters.append(Agent.project_id == project_id)
    if agent_id is not None:
        agent_filters.append(Agent.id == agent_id)

    total_agents = await _count(session, Agent, *agent_filters)
    by_status = await _grouped(
        session,
        Agent.status,
        *agent_filters,
    )
    since = _now() - timedelta(days=days - 1)
    conversation_join = (
        (Conversation.agent_id == Agent.id)
        & (Conversation.organization_id == org_id)
        & (Conversation.deleted_at.is_(None))
        & (Conversation.created_at >= since)
    )
    if project_id is not None:
        conversation_join = conversation_join & (Conversation.project_id == project_id)
    stmt = (
        select(
            Agent.id,
            Agent.name,
            Agent.status,
            func.count(Conversation.id).label("convos"),
            func.coalesce(
                func.sum(
                    case(
                        (Conversation.status == ConversationStatus.qualified, 1),
                        else_=0,
                    )
                ),
                0,
            ).label("qualified"),
        )
        .outerjoin(
            Conversation,
            conversation_join,
        )
        .where(*agent_filters)
        .group_by(Agent.id, Agent.name, Agent.status)
        .order_by(func.count(Conversation.id).desc())
        .limit(25)
    )
    rows = (await session.execute(stmt)).all()
    agents = [
        {
            "agent_id": str(r[0]),
            "name": r[1],
            "status": r[2].value if hasattr(r[2], "value") else str(r[2]),
            "conversations": int(r[3]),
            "qualified": int(r[4]),
            "conversion_rate": round((int(r[4]) / int(r[3])) * 100, 1)
            if int(r[3])
            else 0.0,
        }
        for r in rows
    ]
    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {"agents": total_agents},
        "breakdowns": {"by_status": by_status},
        "agents": agents,
    }


async def knowledge_analytics(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    days = _clamp_days(days)
    knowledge_bases = await _count(
        session, KnowledgeBase, KnowledgeBase.organization_id == org_id
    )
    documents = await _count(session, Document, Document.organization_id == org_id)
    docs_by_status = await _grouped(
        session,
        Document.status,
        Document.organization_id == org_id,
        Document.deleted_at.is_(None),
    )
    chunks = await _count(
        session, DocumentChunk, DocumentChunk.organization_id == org_id
    )
    websites = await _count(session, Website, Website.organization_id == org_id)
    pages = int(
        await session.scalar(
            select(func.coalesce(func.sum(Website.pages_count), 0)).where(
                Website.organization_id == org_id, Website.deleted_at.is_(None)
            )
        )
        or 0
    )
    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {
            "knowledge_bases": knowledge_bases,
            "documents": documents,
            "chunks": chunks,
            "websites": websites,
            "crawled_pages": pages,
        },
        "breakdowns": {"documents_by_status": docs_by_status},
    }


async def rag_analytics(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    days = _clamp_days(days)
    base = (
        select(func.count())
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Conversation.organization_id == org_id,
            Message.sender == MessageSender.agent,
        )
    )
    answers = int(await session.scalar(base) or 0)
    grounded = int(
        await session.scalar(base.where(Message.metadata_["grounded"].astext == "true"))
        or 0
    )
    feedback = await _feedback_counts(session, org_id)
    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {
            "answers": answers,
            "grounded_answers": grounded,
            "ungrounded_answers": max(answers - grounded, 0),
            "grounded_rate": round((grounded / answers) * 100, 1) if answers else 0.0,
        },
        "feedback": feedback,
    }


async def widget_analytics(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    days = _clamp_days(days)
    since, start_day, end_day = _window(days)
    widgets = await _count(session, Widget, Widget.organization_id == org_id)
    sessions = await _count(
        session, WidgetSession, WidgetSession.organization_id == org_id
    )
    escalations = await _count(
        session,
        WidgetSession,
        WidgetSession.organization_id == org_id,
        WidgetSession.escalated.is_(True),
    )
    messages = int(
        await session.scalar(
            select(func.coalesce(func.sum(WidgetSession.message_count), 0)).where(
                WidgetSession.organization_id == org_id
            )
        )
        or 0
    )
    by_event = await _grouped(
        session, WidgetEvent.event, WidgetEvent.organization_id == org_id
    )
    sess_rows = await _daily_counts(
        session,
        org_id,
        table=WidgetSession,
        date_col=WidgetSession.created_at,
        since=since,
        org_col=WidgetSession.organization_id,
    )
    leads = int(by_event.get("lead", 0))
    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {
            "widgets": widgets,
            "sessions": sessions,
            "messages": messages,
            "escalations": escalations,
            "leads": leads,
            "escalation_rate": round((escalations / sessions) * 100, 1)
            if sessions
            else 0.0,
        },
        "series": {"sessions": _fill_series(sess_rows, start_day, end_day)},
        "breakdowns": {"by_event": by_event},
    }
