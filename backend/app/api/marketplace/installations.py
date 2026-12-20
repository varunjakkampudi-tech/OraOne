"""Marketplace installation endpoints: list / install / uninstall (split from routes.py)."""

from __future__ import annotations

import uuid
from typing import Optional
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response,
    status,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy import (
    desc,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.agent import (
    Agent,
    AgentStatus,
    AgentType,
)
from app.database.models.agent_config import AgentConfig
from app.database.models.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseStatus,
)
from app.database.models.marketplace import (
    InstallStatus,
    MarketplaceInstallation,
)
from app.database.models.workflow import (
    StepType,
    Workflow,
    WorkflowStatus,
    WorkflowStep,
    WorkflowTrigger,
)
from app.core.model_catalogue import (
    SAFE_DEFAULT_MODEL,
    get_model,
)
from app.core.permissions import Permission
from app.database.session import get_db
from app.middleware.org_context import OrgContext
from app.middleware.project_context import (
    ProjectContext,
    get_current_project,
)
from app.services import marketplace as catalog
from app.services.audit import audit
from app.services.authorization import require_permission
from app.api.marketplace.helpers import (
    _integration_states,
    _requirement_reads,
)
from app.api.marketplace.schemas import (
    InstallResponse,
    InstallationRead,
)

router = APIRouter(prefix="/api/marketplace", tags=["marketplace"])


@router.get("/installations", response_model=list[InstallationRead])
async def list_installations(
    pctx: ProjectContext = Depends(get_current_project),
    db: AsyncSession = Depends(get_db),
) -> list[MarketplaceInstallation]:
    rows = await db.scalars(
        select(MarketplaceInstallation)
        .where(MarketplaceInstallation.organization_id == pctx.organization_id)
        .where(MarketplaceInstallation.project_id == pctx.project_id)
        .where(MarketplaceInstallation.status == InstallStatus.installed)
        .order_by(desc(MarketplaceInstallation.created_at))
    )
    return list(rows.all())


@router.post(
    "/listings/{slug}/install",
    response_model=InstallResponse,
    status_code=status.HTTP_201_CREATED,
)
async def install_listing(
    slug: str,
    _: OrgContext = Depends(require_permission(Permission.AGENTS_WRITE)),
    pctx: ProjectContext = Depends(get_current_project),
    db: AsyncSession = Depends(get_db),
) -> InstallResponse:
    item = catalog.get_listing(slug)
    if item is None:
        raise HTTPException(status_code=404, detail="Listing not found.")
    ctx = pctx.org

    async def _existing_install() -> MarketplaceInstallation | None:
        # Installations belong to a project: the same blueprint may be installed
        # once per project.
        return await db.scalar(
            select(MarketplaceInstallation)
            .where(MarketplaceInstallation.organization_id == ctx.organization_id)
            .where(MarketplaceInstallation.project_id == pctx.project_id)
            .where(MarketplaceInstallation.listing_slug == slug)
            .where(MarketplaceInstallation.status == InstallStatus.installed)
        )

    # Idempotent: if already installed in this project, return the existing record.
    existing = await _existing_install()
    if existing is not None:
        return InstallResponse(
            installation=InstallationRead.model_validate(existing),
            agent_id=existing.agent_id,
        )

    # Gate on real capability: integrations must be connected, workflow blueprints
    # must use only triggers and steps the engine supports. Nothing is installed
    # silently when a requirement is missing.
    states = await _integration_states(db, ctx.organization_id)
    evaluation = catalog.evaluate_listing(item, states)
    if not evaluation.installable:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=" ".join(evaluation.blocking_messages)
            or "This listing cannot be installed yet.",
        )

    blueprint = item.get("blueprint", {})
    agent_id: Optional[uuid.UUID] = None
    workflow_id: Optional[uuid.UUID] = None
    kb_id: Optional[str] = None

    # Agent templates provision a real, ready-to-use Agent in the active project.
    if item["category"] == "agent_template":
        agent = Agent(
            organization_id=ctx.organization_id,
            project_id=pctx.project_id,
            name=item["name"],
            description=item["summary"],
            type=AgentType.chat,
            status=AgentStatus.draft,
            # Blueprint models outside the catalogue fall back to the cheap
            # default; plan entitlement is enforced again at runtime.
            model=(
                blueprint.get("model")
                if get_model(str(blueprint.get("model") or "")) is not None
                else SAFE_DEFAULT_MODEL
            ),
            created_by_user_id=ctx.user_id,
        )
        db.add(agent)
        await db.flush()
        cfg = AgentConfig(
            agent_id=agent.id,
            system_prompt=blueprint.get("system_prompt"),
            temperature=0.70,
            voice=blueprint.get("voice"),
            language=blueprint.get("language", "en"),
            greeting=blueprint.get("greeting"),
            max_tokens=1024,
        )
        db.add(cfg)
        await db.flush()
        agent_id = agent.id

        # Provision a starter knowledge base reflecting the template's structure.
        try:
            topics = blueprint.get("knowledge_structure") or []
            kb = KnowledgeBase(
                organization_id=ctx.organization_id,
                project_id=pctx.project_id,
                name=f"{item['name']} Knowledge",
                description=(
                    "Starter knowledge base. Suggested structure: " + ", ".join(topics)
                    if topics
                    else "Starter knowledge base."
                ),
                status=KnowledgeBaseStatus.draft,
            )
            db.add(kb)
            await db.flush()
            kb_id = str(kb.id)
        except Exception:  # noqa: BLE001 — never block the agent install
            kb_id = None

    # Supported workflow blueprints become a DRAFT workflow: the user reviews and
    # activates it. Steps carry only their type, so they need configuration first.
    if item["category"] == "workflow" and evaluation.creates_workflow:
        workflow = Workflow(
            organization_id=ctx.organization_id,
            project_id=pctx.project_id,
            name=item["name"],
            description=item["summary"],
            status=WorkflowStatus.draft,
            trigger_type=WorkflowTrigger(blueprint["trigger"]),
            trigger_config={},
            created_by=ctx.user_id,
        )
        db.add(workflow)
        await db.flush()
        for order, step_type in enumerate(blueprint.get("steps") or []):
            db.add(
                WorkflowStep(
                    workflow_id=workflow.id,
                    organization_id=ctx.organization_id,
                    order_index=order,
                    type=StepType(step_type),
                    name=step_type,
                    config={},
                )
            )
        workflow_id = workflow.id

    requirement_snapshot = [r.as_dict() for r in evaluation.requirements]
    row = MarketplaceInstallation(
        organization_id=ctx.organization_id,
        project_id=pctx.project_id,
        installed_by_user_id=ctx.user_id,
        agent_id=agent_id,
        listing_slug=item["slug"],
        listing_name=item["name"],
        category=item["category"],
        status=InstallStatus.installed,
        meta={
            "blueprint": blueprint,
            "knowledge_base_id": kb_id
            if item["category"] == "agent_template"
            else None,
            "workflow_id": str(workflow_id) if workflow_id else None,
            "requirements": requirement_snapshot,
        },
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        # A concurrent install won the race. Rolling back also removes the agent,
        # knowledge base and workflow created above, so nothing is left half-installed.
        await db.rollback()
        winner = await _existing_install()
        if winner is None:
            raise HTTPException(status_code=409, detail="Installation conflict. Retry.")
        return InstallResponse(
            installation=InstallationRead.model_validate(winner),
            agent_id=winner.agent_id,
        )
    await db.refresh(row)

    audit(
        "install",
        resource="marketplace_listing",
        resource_id=item["slug"],
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        meta={
            "category": item["category"],
            "agent_id": str(agent_id) if agent_id else None,
            "workflow_id": str(workflow_id) if workflow_id else None,
        },
    )
    return InstallResponse(
        installation=InstallationRead.model_validate(row),
        agent_id=agent_id,
        workflow_id=workflow_id,
        requirements=_requirement_reads(evaluation),
    )


@router.delete(
    "/installations/{installation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def uninstall_listing(
    installation_id: uuid.UUID,
    _: OrgContext = Depends(require_permission(Permission.AGENTS_WRITE)),
    pctx: ProjectContext = Depends(get_current_project),
    db: AsyncSession = Depends(get_db),
) -> Response:
    ctx = pctx.org
    row = await db.scalar(
        select(MarketplaceInstallation)
        .where(MarketplaceInstallation.id == installation_id)
        .where(MarketplaceInstallation.organization_id == ctx.organization_id)
        .where(MarketplaceInstallation.project_id == pctx.project_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Installation not found.")
    row.status = InstallStatus.removed
    await db.commit()
    audit(
        "uninstall",
        resource="marketplace_listing",
        resource_id=row.listing_slug,
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
