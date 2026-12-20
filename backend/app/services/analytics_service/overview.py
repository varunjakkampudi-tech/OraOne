"""Organization overview roll-up."""

from __future__ import annotations

from app.services.analytics_service.common import (
    Agent,
    AsyncSession,
    Conversation,
    ConversationChannel,
    ConversationStatus,
    DEFAULT_DAYS,
    Date,
    Document,
    KnowledgeBase,
    MemberStatus,
    Message,
    Optional,
    OrganizationMember,
    RunStatus,
    Workflow,
    WorkflowRun,
    _clamp_days,
    _count,
    _daily_counts,
    _fill_series,
    _grouped,
    _now,
    cast,
    func,
    select,
    timedelta,
    uuid,
)


async def org_overview(
    session: AsyncSession,
    org_id: uuid.UUID,
    days: int = DEFAULT_DAYS,
    *,
    project_id: Optional[uuid.UUID] = None,
) -> dict:
    days = _clamp_days(days)
    now = _now()
    since = now - timedelta(days=days - 1)
    start_day = since.date()
    end_day = now.date()

    # ── project scoping (optional) ──
    # When ``project_id`` is given, restrict every project-scoped entity to
    # that project's namespace. WorkflowRun / Message have no project_id
    # column, so they're scoped via their parent (Workflow / Conversation).
    proj = project_id is not None
    agent_proj = [Agent.project_id == project_id] if proj else []
    conv_proj = [Conversation.project_id == project_id] if proj else []
    wf_proj = [Workflow.project_id == project_id] if proj else []
    kb_proj = [KnowledgeBase.project_id == project_id] if proj else []
    doc_proj = [Document.project_id == project_id] if proj else []
    wfrun_proj = (
        [
            WorkflowRun.workflow_id.in_(
                select(Workflow.id).where(Workflow.project_id == project_id)
            )
        ]
        if proj
        else []
    )
    conv_proj_cond = Conversation.project_id == project_id if proj else None
    wfrun_proj_cond = (
        WorkflowRun.workflow_id.in_(
            select(Workflow.id).where(Workflow.project_id == project_id)
        )
        if proj
        else None
    )

    # ── totals ──
    agents = await _count(session, Agent, Agent.organization_id == org_id, *agent_proj)
    conversations = await _count(
        session, Conversation, Conversation.organization_id == org_id, *conv_proj
    )
    workflows = await _count(
        session, Workflow, Workflow.organization_id == org_id, *wf_proj
    )
    workflow_runs = await _count(
        session, WorkflowRun, WorkflowRun.organization_id == org_id, *wfrun_proj
    )
    knowledge_bases = await _count(
        session, KnowledgeBase, KnowledgeBase.organization_id == org_id, *kb_proj
    )
    documents = await _count(
        session, Document, Document.organization_id == org_id, *doc_proj
    )
    members = await _count(
        session,
        OrganizationMember,
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == MemberStatus.active,
    )
    # messages are scoped via their conversation
    msg_stmt = (
        select(func.count())
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.organization_id == org_id)
    )
    if proj:
        msg_stmt = msg_stmt.where(Conversation.project_id == project_id)
    messages = int(await session.scalar(msg_stmt) or 0)

    qualified = await _count(
        session,
        Conversation,
        Conversation.organization_id == org_id,
        Conversation.status == ConversationStatus.qualified,
        *conv_proj,
    )
    conversion_rate = (
        round((qualified / conversations) * 100, 1) if conversations else 0.0
    )

    # ── time series (zero-filled) ──
    conv_rows = await _daily_counts(
        session,
        org_id,
        table=Conversation,
        date_col=Conversation.created_at,
        since=since,
        org_col=Conversation.organization_id,
        extra_condition=conv_proj_cond,
    )
    run_rows = await _daily_counts(
        session,
        org_id,
        table=WorkflowRun,
        date_col=WorkflowRun.created_at,
        since=since,
        org_col=WorkflowRun.organization_id,
        extra_condition=wfrun_proj_cond,
    )
    msg_rows = await _daily_counts(
        session,
        org_id,
        table=Message,
        date_col=Message.created_at,
        since=since,
        extra_join=(Conversation, Message.conversation_id == Conversation.id),
        org_col=Conversation.organization_id,
        extra_condition=conv_proj_cond,
    )

    # ── daily qualified conversations (drives the Resolution Rate trend) ──
    qual_day = cast(Conversation.created_at, Date).label("day")
    qual_stmt = (
        select(qual_day, func.count())
        .where(Conversation.organization_id == org_id)
        .where(Conversation.created_at >= since)
        .where(Conversation.status == ConversationStatus.qualified)
        .group_by(qual_day)
        .order_by(qual_day)
    )
    if proj:
        qual_stmt = qual_stmt.where(Conversation.project_id == project_id)
    qual_rows = [(r[0], int(r[1])) for r in (await session.execute(qual_stmt)).all()]

    # ── daily distinct agents with activity (Active Agents trend) ──
    aa_day = cast(Conversation.created_at, Date).label("day")
    aa_stmt = (
        select(aa_day, func.count(func.distinct(Conversation.agent_id)))
        .where(Conversation.organization_id == org_id)
        .where(Conversation.created_at >= since)
        .where(Conversation.agent_id.is_not(None))
        .group_by(aa_day)
        .order_by(aa_day)
    )
    if proj:
        aa_stmt = aa_stmt.where(Conversation.project_id == project_id)
    active_agent_rows = [
        (r[0], int(r[1])) for r in (await session.execute(aa_stmt)).all()
    ]

    # dense daily resolution-rate series (qualified / total, per day)
    conv_have = {r[0]: int(r[1]) for r in conv_rows}
    qual_have = {r[0]: int(r[1]) for r in qual_rows}
    resolution_series: list[dict] = []
    _cursor = start_day
    while _cursor <= end_day:
        _tot = conv_have.get(_cursor, 0)
        _q = qual_have.get(_cursor, 0)
        resolution_series.append(
            {
                "date": _cursor.isoformat(),
                "count": round((_q / _tot) * 100, 1) if _tot else 0.0,
            }
        )
        _cursor += timedelta(days=1)

    # ── breakdowns ──
    by_channel = await _grouped(
        session,
        Conversation.channel,
        Conversation.organization_id == org_id,
        Conversation.deleted_at.is_(None),
        *conv_proj,
    )
    by_status = await _grouped(
        session,
        Conversation.status,
        Conversation.organization_id == org_id,
        Conversation.deleted_at.is_(None),
        *conv_proj,
    )
    runs_by_status = await _grouped(
        session,
        WorkflowRun.status,
        WorkflowRun.organization_id == org_id,
        *wfrun_proj,
    )

    # ensure every channel/run-status key is present (zero default)
    channels = {c.value: by_channel.get(c.value, 0) for c in ConversationChannel}
    run_statuses = {s.value: runs_by_status.get(s.value, 0) for s in RunStatus}

    # ── top agents by conversation volume ──
    top_stmt = (
        select(Agent.id, Agent.name, func.count(Conversation.id).label("convos"))
        .join(Conversation, Conversation.agent_id == Agent.id)
        .where(Agent.organization_id == org_id)
        .where(Conversation.deleted_at.is_(None))
        .group_by(Agent.id, Agent.name)
        .order_by(func.count(Conversation.id).desc())
        .limit(5)
    )
    if proj:
        top_stmt = top_stmt.where(Agent.project_id == project_id)
    top_rows = (await session.execute(top_stmt)).all()
    top_agents = [
        {"agent_id": str(r[0]), "name": r[1], "conversations": int(r[2])}
        for r in top_rows
    ]

    return {
        "range_days": days,
        "generated_at": now,
        "totals": {
            "agents": agents,
            "conversations": conversations,
            "messages": messages,
            "workflows": workflows,
            "workflow_runs": workflow_runs,
            "knowledge_bases": knowledge_bases,
            "documents": documents,
            "members": members,
            "qualified_conversations": qualified,
            "conversion_rate": conversion_rate,
        },
        "series": {
            "conversations": _fill_series(conv_rows, start_day, end_day),
            "messages": _fill_series(msg_rows, start_day, end_day),
            "workflow_runs": _fill_series(run_rows, start_day, end_day),
            "resolution_rate": resolution_series,
            "active_agents": _fill_series(active_agent_rows, start_day, end_day),
        },
        "breakdowns": {
            "conversations_by_channel": channels,
            "conversations_by_status": by_status,
            "workflow_runs_by_status": run_statuses,
        },
        "top_agents": top_agents,
    }
