"""Agent collection endpoints: list / create / model picker (split from routes.py)."""

from __future__ import annotations

from typing import Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Query,
    status,
)
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.agents.helpers import (
    _DEFAULT_LANGUAGE,
    _DEFAULT_TEMPERATURE,
    _load_for_org,
    _parse_enum,
    _snapshot,
    _to_read_model,
    _validate_knowledge_base_ids,
)
from app.core.model_catalogue import SAFE_DEFAULT_MODEL
from app.core.permissions import Permission
from app.database.models.agent import Agent, AgentStatus, AgentType
from app.database.models.agent_config import AgentConfig
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_permission,
)
from app.middleware.project_context import ProjectContext, get_current_project
from app.schemas.agents import (
    AgentCreate,
    AgentListResponse,
    AgentRead,
)
from app.services import agent_website_service, model_router_service, usage_service
from app.services.audit import audit

router = APIRouter(prefix="/api/agents", tags=["agents"])


@router.get(
    "",
    response_model=AgentListResponse,
    summary="List agents",
    description=(
        "Paginated list of agents in the caller's organization. "
        "Supports free-text search across `name` and `description`, "
        "and exact filters for `type`, `status`, and `model`. "
        "Soft-deleted agents are excluded."
    ),
)
async def list_agents(
    q: Optional[str] = Query(
        default=None,
        max_length=200,
        description="Search by name or description (case-insensitive, substring).",
    ),
    type_: Optional[str] = Query(
        default=None, alias="type", description="Filter by AgentType."
    ),
    status_: Optional[str] = Query(
        default=None, alias="status", description="Filter by AgentStatus."
    ),
    model: Optional[str] = Query(
        default=None, description="Filter by LLM model (exact match)."
    ),
    limit: int = Query(default=20, ge=1, le=100, description="Page size (1-100)."),
    offset: int = Query(default=0, ge=0, description="Page offset."),
    sort: str = Query(
        default="-created_at",
        pattern="^-?(created_at|updated_at|name)$",
        description="Sort field. Prefix with `-` for descending.",
    ),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> AgentListResponse:
    ctx = pctx.org
    base_filters = [
        Agent.organization_id == ctx.organization_id,
        Agent.project_id == pctx.project_id,
        Agent.deleted_at.is_(None),
    ]
    if type_:
        base_filters.append(Agent.type == _parse_enum(AgentType, type_, field="type"))
    if status_:
        base_filters.append(
            Agent.status == _parse_enum(AgentStatus, status_, field="status")
        )
    if model:
        base_filters.append(Agent.model == model)
    if q:
        like = f"%{q.strip()}%"
        base_filters.append(or_(Agent.name.ilike(like), Agent.description.ilike(like)))

    total = await session.scalar(select(func.count(Agent.id)).where(*base_filters)) or 0

    # Sort
    sort_field = sort.lstrip("-")
    sort_dir = desc if sort.startswith("-") else asc
    col = {
        "created_at": Agent.created_at,
        "updated_at": Agent.updated_at,
        "name": Agent.name,
    }[sort_field]

    # Secondary id order: rows sharing the sort value (same name or
    # timestamp) otherwise page in unspecified database order.
    rows = (
        await session.scalars(
            select(Agent)
            .options(selectinload(Agent.config))
            .where(*base_filters)
            .order_by(sort_dir(col), Agent.id.asc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    audit(
        "read",
        resource="agent",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        meta={
            "q": q,
            "type": type_,
            "status": status_,
            "model": model,
            "limit": limit,
            "offset": offset,
            "sort": sort,
            "returned": len(rows),
            "total": total,
        },
    )

    return AgentListResponse(
        items=[_to_read_model(a) for a in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=AgentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an agent",
    description="Create a new agent and its 1:1 `agent_configs` sidecar in a single transaction.",
    dependencies=[Depends(require_permission(Permission.AGENTS_WRITE))],
)
async def create_agent(
    payload: AgentCreate,
    background: BackgroundTasks,
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> AgentRead:
    ctx = pctx.org
    agent_type = _parse_enum(AgentType, payload.type, field="type")
    agent_status = (
        _parse_enum(AgentStatus, payload.status, field="status")
        if payload.status
        else AgentStatus.draft
    )
    knowledge_base_ids = None
    if payload.knowledge_base_ids is not None:
        knowledge_base_ids = await _validate_knowledge_base_ids(
            session,
            knowledge_base_ids=payload.knowledge_base_ids,
            organization_id=ctx.organization_id,
            project_id=pctx.project_id,
        )

    # Phase 12 Module 2: enforce the plan's agent quota before creating.
    await usage_service.enforce_quota(session, ctx.organization_id, "agents")

    # Model allowlist: an owner may only pick a catalogue model their plan
    # entitles them to. Default is the cheap catalogue model.
    chosen_model = SAFE_DEFAULT_MODEL
    if payload.model:
        chosen_model = await model_router_service.validate_agent_model(
            session, ctx.organization_id, payload.model
        )

    agent = Agent(
        organization_id=ctx.organization_id,
        project_id=pctx.project_id,
        name=payload.name,
        description=payload.description,
        type=agent_type,
        status=agent_status,
        model=chosen_model,
        avatar_url=payload.avatar_url,
        created_by_user_id=ctx.user_id,
    )
    session.add(agent)
    await session.flush()  # populate agent.id

    cfg = AgentConfig(
        agent_id=agent.id,
        system_prompt=payload.system_prompt,
        temperature=payload.temperature
        if payload.temperature is not None
        else _DEFAULT_TEMPERATURE,
        voice=payload.voice,
        language=payload.language or _DEFAULT_LANGUAGE,
        greeting=payload.greeting,
        max_tokens=payload.max_tokens if payload.max_tokens is not None else 1024,
        config={
            **(
                {"website_url": payload.website_url.strip()}
                if payload.website_url
                else {}
            ),
            **(
                {"knowledge_base_ids": [str(value) for value in knowledge_base_ids]}
                if knowledge_base_ids is not None
                else {}
            ),
        },
    )
    session.add(cfg)
    await session.flush()
    # Make the relationship visible to the response serializer in this txn.
    agent.config = cfg

    await session.commit()
    # Re-load to get DB-side defaults (created_at, updated_at).
    reloaded = await _load_for_org(
        session, agent_id=agent.id, organization_id=ctx.organization_id
    )
    assert reloaded is not None
    agent = reloaded

    # If a website was supplied at creation, start crawling it into a knowledge
    # base right away so the agent begins learning from the site immediately.
    # Best-effort: agent creation must never fail because the crawl couldn't
    # start. update_agent's activation path dedupes on the same site, so an
    # agent created here and activated later won't crawl twice.
    if payload.website_url and payload.website_url.strip():
        try:
            await agent_website_service.provision_website_crawl(
                session, agent, payload.website_url.strip(), background
            )
        except Exception as exc:  # noqa: BLE001 — creation must survive crawl setup errors
            import logging

            logging.getLogger("app.agents").warning(
                "website crawl provisioning failed for new agent %s: %s", agent.id, exc
            )
        reloaded = await _load_for_org(
            session, agent_id=agent.id, organization_id=ctx.organization_id
        )
        assert reloaded is not None
        agent = reloaded

    audit(
        "create",
        resource="agent",
        resource_id=str(agent.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after=_snapshot(agent),
    )
    return _to_read_model(agent)


@router.get(
    "/models",
    summary="List AI models this organization can assign to an agent",
)
async def list_agent_models(
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """Member-readable model picker source for the agent builder.

    Returns the org's usable models (entitled by plan and not org-disabled)
    plus the policy default. Adding a model to the backend catalogue makes it
    appear here automatically — no per-agent config migration needed.
    """
    from app.services import model_router_service

    view = await model_router_service.router_view(session, ctx.organization_id)
    models = [
        {
            "id": m["id"],
            "label": m["label"],
            "vendor": m["vendor"],
            "tier": m["tier"],
            "enabled": bool(m["enabled"]),
        }
        for m in view["models"]
        if m["enabled"]
    ]
    return {"models": models, "default_model": view["default_model"]}
