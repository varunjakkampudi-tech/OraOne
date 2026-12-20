"""Integration catalog and single-integration read endpoints."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import (
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.integrations.routes.common import (
    _LIVE_STATUSES,
    _catalog_item,
    _integration_for_org,
    _setup_message,
    router,
)
from app.connectors import registry
from app.database.models.integration import Integration
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)
from app.middleware.project_context import (
    ProjectContext,
    get_current_project,
)
from app.schemas.integrations import (
    IntegrationCatalogEntry,
    IntegrationCatalogResponse,
    IntegrationRead,
)
from app.services import oauth_service


@router.get(
    "/api/integrations",
    response_model=IntegrationCatalogResponse,
    summary="List the integration catalog with this org's connection status",
)
async def list_integrations(
    category: Optional[str] = Query(default=None),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> IntegrationCatalogResponse:
    ctx = pctx.org
    connected = {
        i.provider: i
        for i in (
            await session.scalars(
                select(Integration)
                .where(Integration.organization_id == ctx.organization_id)
                .where(Integration.project_id == pctx.project_id)
                .where(Integration.deleted_at.is_(None))
            )
        ).all()
    }

    items: list[IntegrationCatalogEntry] = []
    for spec in registry.list_specs():
        if category and spec.category != category:
            continue
        row = connected.get(spec.provider)
        is_connected = row is not None and row.status in _LIVE_STATUSES
        setup = registry.provider_setup_status(
            spec,
            connected=is_connected,
            oauth_configured=oauth_service.is_configured(spec.provider),
        )
        items.append(
            IntegrationCatalogEntry(
                catalog=_catalog_item(spec),
                integration=(
                    IntegrationRead.model_validate(row.__dict__) if row else None
                ),
                setup_status=setup,
                setup_message=_setup_message(spec, setup),
            )
        )
    return IntegrationCatalogResponse(items=items, total=len(items))


@router.get(
    "/api/integrations/{integration_id}",
    response_model=IntegrationRead,
    summary="Get one connected integration",
)
async def get_integration(
    integration_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> IntegrationRead:
    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )
    return IntegrationRead.model_validate(row.__dict__)
