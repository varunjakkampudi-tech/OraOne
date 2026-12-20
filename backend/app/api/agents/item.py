"""Single-agent endpoints: get / update / delete (split from routes.py)."""

from __future__ import annotations

import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Response,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.agents.helpers import (
    _load_for_org,
    _parse_enum,
    _snapshot,
    _to_read_model,
    _validate_knowledge_base_ids,
)
from app.core.permissions import Permission
from app.database.models.agent import AgentStatus, AgentType
from app.database.models.agent_config import AgentConfig
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_permission,
    require_role,
)
from app.middleware.project_context import ProjectContext, get_current_project
from app.schemas.agents import AgentRead, AgentUpdate
from app.services import agent_lifecycle, agent_website_service, model_router_service
from app.services.audit import audit

router = APIRouter(prefix="/api/agents", tags=["agents"])


@router.get(
    "/{agent_id}",
    response_model=AgentRead,
    summary="Get one agent",
)
async def get_agent(
    agent_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> AgentRead:
    agent = await _load_for_org(
        session, agent_id=agent_id, organization_id=ctx.organization_id
    )
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found."
        )
    return _to_read_model(agent)


@router.put(
    "/{agent_id}",
    response_model=AgentRead,
    summary="Update an agent",
    description=(
        "Partial update — any omitted field is left unchanged. "
        "Updates to `system_prompt`, `temperature`, `voice`, `language`, "
        "`greeting`, or `max_tokens` are applied to the 1:1 `agent_configs` row."
    ),
    dependencies=[Depends(require_permission(Permission.AGENTS_WRITE))],
)
async def update_agent(
    agent_id: uuid.UUID,
    payload: AgentUpdate,
    background: BackgroundTasks,
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> AgentRead:
    ctx = pctx.org
    agent = await _load_for_org(
        session, agent_id=agent_id, organization_id=ctx.organization_id
    )
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found."
        )

    knowledge_base_ids = None
    clear_knowledge_binding = (
        "knowledge_base_ids" in payload.model_fields_set
        and payload.knowledge_base_ids is None
    )
    if payload.knowledge_base_ids is not None:
        if agent.project_id != pctx.project_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Agent and knowledge bases must belong to the active project.",
            )
        knowledge_base_ids = await _validate_knowledge_base_ids(
            session,
            knowledge_base_ids=payload.knowledge_base_ids,
            organization_id=ctx.organization_id,
            project_id=pctx.project_id,
        )

    before = _snapshot(agent)
    previous_status = agent.status

    # Agent fields
    if payload.name is not None:
        agent.name = payload.name
    if payload.description is not None:
        agent.description = payload.description
    if payload.type is not None:
        agent.type = _parse_enum(AgentType, payload.type, field="type")
    if payload.model is not None:
        agent.model = await model_router_service.validate_agent_model(
            session, ctx.organization_id, payload.model
        )
    if payload.avatar_url is not None:
        agent.avatar_url = payload.avatar_url

    # Status is applied AFTER config changes below, so an activation request
    # that arrives together with a freshly-set system prompt is judged against
    # the new config.
    requested_status = (
        _parse_enum(AgentStatus, payload.status, field="status")
        if payload.status is not None
        else None
    )

    # Config fields — ensure the sidecar exists for legacy rows.
    cfg = agent.config
    cfg_changed = (
        payload.system_prompt is not None
        or payload.temperature is not None
        or payload.voice is not None
        or payload.language is not None
        or payload.greeting is not None
        or payload.max_tokens is not None
        or payload.website_url is not None
        or payload.assistant_profile is not None
        or payload.knowledge_base_ids is not None
        or clear_knowledge_binding
    )
    if cfg_changed and cfg is None:
        cfg = AgentConfig(agent_id=agent.id)
        session.add(cfg)
        agent.config = cfg
    if cfg is not None:
        if payload.system_prompt is not None:
            cfg.system_prompt = payload.system_prompt
        if payload.temperature is not None:
            cfg.temperature = payload.temperature
        if payload.voice is not None:
            cfg.voice = payload.voice
        if payload.language is not None:
            cfg.language = payload.language
        if payload.greeting is not None:
            cfg.greeting = payload.greeting
        if payload.max_tokens is not None:
            cfg.max_tokens = payload.max_tokens
        if payload.website_url is not None:
            # Reassign (not mutate) so SQLAlchemy flags the JSONB dirty.
            cfg.config = {
                **(cfg.config or {}),
                "website_url": payload.website_url.strip(),
            }
        if payload.assistant_profile is not None:
            cfg.config = {
                **(cfg.config or {}),
                "assistant_profile": payload.assistant_profile,
            }
        if knowledge_base_ids is not None:
            cfg.config = {
                **(cfg.config or {}),
                "knowledge_base_ids": [str(value) for value in knowledge_base_ids],
            }
        elif clear_knowledge_binding:
            # Explicit null restores "all active knowledge" (no binding).
            cfg.config = {
                k: v for k, v in (cfg.config or {}).items() if k != "knowledge_base_ids"
            }

    # Apply the requested status now that config reflects this update.
    # An agent can only become Active once it meets the minimum requirements.
    if requested_status is not None:
        if requested_status == AgentStatus.active and not agent_lifecycle.is_ready(
            agent
        ):
            missing = agent_lifecycle.missing_requirements(agent)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Agent is incomplete — add "
                    + ", ".join(missing)
                    + " before activating."
                ),
            )
        agent.status = requested_status

    await session.commit()
    agent = await _load_for_org(
        session, agent_id=agent.id, organization_id=ctx.organization_id
    )
    assert agent is not None

    # On the draft/paused → active transition, auto-crawl the agent's website
    # (if any) into a knowledge base. Best-effort: never blocks activation.
    became_active = (
        requested_status == AgentStatus.active and previous_status != AgentStatus.active
    )
    if became_active and agent.config and isinstance(agent.config.config, dict):
        site = agent.config.config.get("website_url")
        if site:
            try:
                await agent_website_service.provision_website_crawl(
                    session, agent, site, background
                )
            except Exception as exc:  # noqa: BLE001 — deploy must survive crawl setup errors
                import logging

                logging.getLogger("app.agents").warning(
                    "website crawl provisioning failed for agent %s: %s", agent.id, exc
                )
            agent = await _load_for_org(
                session, agent_id=agent.id, organization_id=ctx.organization_id
            )
            assert agent is not None

    audit(
        "update",
        resource="agent",
        resource_id=str(agent_id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        before=before,
        after=_snapshot(agent),
    )
    return _to_read_model(agent)


@router.delete(
    "/{agent_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Soft-delete an agent",
    description="Sets `deleted_at`. Owner / admin role required.",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def delete_agent(
    agent_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> Response:
    agent = await _load_for_org(
        session, agent_id=agent_id, organization_id=ctx.organization_id
    )
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found."
        )

    from datetime import datetime, timezone

    before = _snapshot(agent)
    agent.deleted_at = datetime.now(timezone.utc)
    await session.commit()

    audit(
        "delete",
        resource="agent",
        resource_id=str(agent_id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        before=before,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
