"""Workflow, integration and cost analytics."""

from __future__ import annotations

from app.services.analytics_service.common import (
    Agent,
    AsyncSession,
    Conversation,
    DEFAULT_DAYS,
    Date,
    Float,
    Integration,
    MODEL_PRICING,
    Message,
    MessageSender,
    Project,
    RunStatus,
    SyncJob,
    Workflow,
    WorkflowRun,
    _clamp_days,
    _count,
    _daily_counts,
    _fill_series,
    _grouped,
    _now,
    _price_for,
    _token_sum,
    _window,
    cast,
    func,
    select,
    text,
    timedelta,
    uuid,
)


async def workflow_analytics(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    days = _clamp_days(days)
    since, start_day, end_day = _window(days)
    workflows = await _count(session, Workflow, Workflow.organization_id == org_id)
    runs = await _count(session, WorkflowRun, WorkflowRun.organization_id == org_id)
    succeeded = await _count(
        session,
        WorkflowRun,
        WorkflowRun.organization_id == org_id,
        WorkflowRun.status == RunStatus.completed,
    )
    by_status = await _grouped(
        session, WorkflowRun.status, WorkflowRun.organization_id == org_id
    )
    run_rows = await _daily_counts(
        session,
        org_id,
        table=WorkflowRun,
        date_col=WorkflowRun.created_at,
        since=since,
        org_col=WorkflowRun.organization_id,
    )
    top_stmt = (
        select(Workflow.id, Workflow.name, Workflow.run_count, Workflow.success_count)
        .where(Workflow.organization_id == org_id, Workflow.deleted_at.is_(None))
        .order_by(Workflow.run_count.desc())
        .limit(10)
    )
    top = [
        {
            "workflow_id": str(r[0]),
            "name": r[1],
            "runs": int(r[2] or 0),
            "successes": int(r[3] or 0),
        }
        for r in (await session.execute(top_stmt)).all()
    ]
    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {
            "workflows": workflows,
            "runs": runs,
            "succeeded": succeeded,
            "success_rate": round((succeeded / runs) * 100, 1) if runs else 0.0,
        },
        "series": {"runs": _fill_series(run_rows, start_day, end_day)},
        "breakdowns": {
            "runs_by_status": {s.value: by_status.get(s.value, 0) for s in RunStatus}
        },
        "top_workflows": top,
    }


async def integration_analytics(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    days = _clamp_days(days)
    integrations = await _count(
        session, Integration, Integration.organization_id == org_id
    )
    by_status = await _grouped(
        session,
        Integration.status,
        Integration.organization_id == org_id,
        Integration.deleted_at.is_(None),
    )
    sync_jobs = await _count(session, SyncJob, SyncJob.organization_id == org_id)
    jobs_by_status = await _grouped(
        session, SyncJob.status, SyncJob.organization_id == org_id
    )
    docs_synced = int(
        await session.scalar(
            select(func.coalesce(func.sum(SyncJob.documents_synced), 0)).where(
                SyncJob.organization_id == org_id
            )
        )
        or 0
    )
    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {
            "integrations": integrations,
            "sync_jobs": sync_jobs,
            "documents_synced": docs_synced,
        },
        "breakdowns": {
            "integrations_by_status": by_status,
            "sync_jobs_by_status": jobs_by_status,
        },
    }


async def cost_analytics(
    session: AsyncSession, org_id: uuid.UUID, days: int = DEFAULT_DAYS
) -> dict:
    days = _clamp_days(days)
    since, start_day, end_day = _window(days)

    total_tokens = await _token_sum(session, org_id)
    window_tokens = await _token_sum(session, org_id, since=since)

    # Stored per-message cost (USD) lives in agent message metadata as
    # ``cost_usd``; we sum it when present and fall back to a token-based
    # estimate for legacy rows that predate cost accounting.
    cost_stored = cast(Message.metadata_["cost_usd"].astext, Float)

    # ── Tokens & cost grouped by model ───────────────────────────────
    model_stmt = (
        select(
            Message.metadata_["model"].astext.label("model"),
            func.coalesce(func.sum(Message.token_count), 0),
            func.coalesce(func.sum(cost_stored), 0.0),
        )
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Conversation.organization_id == org_id,
            Message.sender == MessageSender.agent,
        )
        .group_by(text("1"))
    )
    by_model: list[dict] = []
    total_cost = 0.0
    for model, tokens, stored in (await session.execute(model_stmt)).all():
        tokens = int(tokens or 0)
        stored = float(stored or 0.0)
        cost = round(stored if stored > 0 else (tokens / 1000.0) * _price_for(model), 4)
        total_cost += cost
        by_model.append({"model": model or "unknown", "tokens": tokens, "cost": cost})
    by_model.sort(key=lambda r: (-r["cost"], r["model"]))

    # ── Cost grouped by agent ────────────────────────────────────────
    agent_stmt = (
        select(
            Agent.name,
            func.coalesce(func.sum(Message.token_count), 0),
            func.coalesce(func.sum(cost_stored), 0.0),
            func.count(func.distinct(Conversation.id)),
        )
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .join(Agent, Conversation.agent_id == Agent.id)
        .where(
            Conversation.organization_id == org_id,
            Message.sender == MessageSender.agent,
        )
        .group_by(Agent.id, Agent.name)
    )
    by_agent: list[dict] = []
    for name, tokens, stored, convos in (await session.execute(agent_stmt)).all():
        tokens = int(tokens or 0)
        stored = float(stored or 0.0)
        cost = round(
            stored if stored > 0 else (tokens / 1000.0) * MODEL_PRICING["default"], 4
        )
        by_agent.append(
            {
                "agent": name or "Unnamed agent",
                "tokens": tokens,
                "cost": cost,
                "conversations": int(convos or 0),
            }
        )
    by_agent.sort(key=lambda r: (-r["cost"], r["agent"]))

    # ── Cost grouped by project ──────────────────────────────────────
    project_stmt = (
        select(
            func.coalesce(Project.name, "Unassigned"),
            func.coalesce(func.sum(Message.token_count), 0),
            func.coalesce(func.sum(cost_stored), 0.0),
            func.count(func.distinct(Conversation.id)),
        )
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .outerjoin(Project, Conversation.project_id == Project.id)
        .where(
            Conversation.organization_id == org_id,
            Message.sender == MessageSender.agent,
        )
        .group_by(text("1"))
    )
    by_project: list[dict] = []
    for name, tokens, stored, convos in (await session.execute(project_stmt)).all():
        tokens = int(tokens or 0)
        stored = float(stored or 0.0)
        cost = round(
            stored if stored > 0 else (tokens / 1000.0) * MODEL_PRICING["default"], 4
        )
        by_project.append(
            {
                "project": name,
                "tokens": tokens,
                "cost": cost,
                "conversations": int(convos or 0),
            }
        )
    by_project.sort(key=lambda r: (-r["cost"], r["project"]))

    # Daily cost series — prefer stored daily cost, else estimate from tokens.
    day = cast(Message.created_at, Date).label("day")
    daily_stmt = (
        select(
            day,
            func.coalesce(func.sum(Message.token_count), 0),
            func.coalesce(func.sum(cost_stored), 0.0),
        )
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.organization_id == org_id, Message.created_at >= since)
        .group_by(day)
    )
    blended = MODEL_PRICING["default"]
    daily = {
        d: (int(t or 0), float(c or 0.0))
        for d, t, c in (await session.execute(daily_stmt)).all()
    }
    cost_series: list[dict] = []
    cursor = start_day
    while cursor <= end_day:
        toks, stored = daily.get(cursor, (0, 0.0))
        cost = round(stored if stored > 0 else (toks / 1000.0) * blended, 4)
        cost_series.append({"date": cursor.isoformat(), "tokens": toks, "cost": cost})
        cursor += timedelta(days=1)

    conversations = await _count(
        session, Conversation, Conversation.organization_id == org_id
    )
    cost_per_conversation = (
        round(total_cost / conversations, 4) if conversations else 0.0
    )
    window_cost = round(sum(p["cost"] for p in cost_series), 4)
    projected_monthly = round(window_cost / max(days, 1) * 30, 2)

    return {
        "range_days": days,
        "generated_at": _now(),
        "totals": {
            "total_tokens": total_tokens,
            "window_tokens": window_tokens,
            "total_cost": round(total_cost, 2),
            "cost_per_conversation": cost_per_conversation,
            "projected_monthly_cost": projected_monthly,
        },
        "series": {"cost": cost_series},
        "breakdowns": {
            "by_model": by_model,
            "by_agent": by_agent,
            "by_project": by_project,
        },
    }
