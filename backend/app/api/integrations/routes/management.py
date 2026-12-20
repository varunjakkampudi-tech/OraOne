"""Disconnect, sync jobs/logs, health, token refresh and analytics."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import (
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy import (
    delete,
    func,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.integrations.routes.common import (
    _integration_for_org,
    log,
    router,
)
from app.connectors import registry
from app.connectors.base import ConnectorError
from app.core import crypto
from app.database.models.document import Document
from app.database.models.document_chunk import DocumentChunk
from app.database.models.integration import IntegrationStatus
from app.database.models.sync_job import (
    SyncJob,
    SyncJobStatus,
)
from app.database.models.sync_log import SyncLog
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_role,
)
from app.schemas.integrations import (
    IntegrationAnalytics,
    IntegrationHealth,
    IntegrationRead,
    SyncJobListResponse,
    SyncJobRead,
    SyncLogListResponse,
    SyncLogRead,
)
from app.services.audit import audit


@router.delete(
    "/api/integrations/{integration_id}",
    status_code=status.HTTP_200_OK,
    summary="Disconnect an integration and remove its synced documents",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def disconnect_integration(
    integration_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
):
    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )

    # Best-effort provider-side token revocation.
    try:
        registry.get_connector(row).disconnect()
    except ConnectorError:
        pass

    # Purge synced documents + their chunks from the Knowledge Base.
    docs = (
        await session.scalars(
            select(Document)
            .where(Document.integration_id == row.id)
            .where(Document.deleted_at.is_(None))
        )
    ).all()
    from datetime import datetime, timezone

    removed = 0
    for doc in docs:
        await session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == doc.id)
        )
        doc.deleted_at = datetime.now(timezone.utc)
        removed += 1

    row.status = IntegrationStatus.disconnected
    row.access_token = None
    row.refresh_token = None
    row.token_expires_at = None
    row.external_account = None
    row.last_error = None
    await session.commit()

    audit(
        "disconnect",
        resource="integration",
        resource_id=str(row.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        meta={"provider": row.provider, "documents_removed": removed},
    )
    return {"detail": "Integration disconnected.", "documents_removed": removed}


@router.get(
    "/api/integrations/{integration_id}/jobs",
    response_model=SyncJobListResponse,
    summary="Recent sync jobs for an integration",
)
async def list_jobs(
    integration_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> SyncJobListResponse:
    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )
    total = int(
        await session.scalar(
            select(func.count(SyncJob.id)).where(SyncJob.integration_id == row.id)
        )
        or 0
    )
    rows = (
        await session.scalars(
            select(SyncJob)
            .where(SyncJob.integration_id == row.id)
            .order_by(SyncJob.created_at.desc())
            .limit(limit)
        )
    ).all()
    return SyncJobListResponse(
        items=[SyncJobRead.model_validate(j.__dict__) for j in rows], total=total
    )


@router.get(
    "/api/integrations/{integration_id}/logs",
    response_model=SyncLogListResponse,
    summary="Recent sync logs for an integration",
)
async def list_logs(
    integration_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> SyncLogListResponse:
    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )
    total = int(
        await session.scalar(
            select(func.count(SyncLog.id)).where(SyncLog.integration_id == row.id)
        )
        or 0
    )
    rows = (
        await session.scalars(
            select(SyncLog)
            .where(SyncLog.integration_id == row.id)
            .order_by(SyncLog.created_at.desc())
            .limit(limit)
        )
    ).all()
    return SyncLogListResponse(
        items=[SyncLogRead.model_validate(l.__dict__) for l in rows], total=total
    )


@router.get(
    "/api/integrations/{integration_id}/health",
    response_model=IntegrationHealth,
    summary="Probe an integration's connectivity / credential health",
)
async def integration_health(
    integration_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> IntegrationHealth:
    from datetime import datetime, timezone

    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )

    token_expired = bool(
        row.token_expires_at and row.token_expires_at <= datetime.now(timezone.utc)
    )

    detail: Optional[str] = None
    status_label = row.status.value
    healthy = row.status == IntegrationStatus.connected and not token_expired

    if row.status == IntegrationStatus.connected and not token_expired:
        # Best-effort live probe — never let a provider failure 500 the API.
        try:
            registry.get_connector(row).health()
            detail = "Connector reachable."
        except ConnectorError as e:
            healthy = False
            status_label = IntegrationStatus.error.value
            detail = str(e)
    elif token_expired:
        status_label = "token_expired"
        detail = "Access token expired — reconnect or refresh."

    return IntegrationHealth(
        provider=row.provider,
        status=status_label,
        healthy=healthy,
        token_expires_at=row.token_expires_at,
        token_expired=token_expired,
        last_synced_at=row.last_synced_at,
        last_error=row.last_error,
        detail=detail,
    )


@router.post(
    "/api/integrations/{integration_id}/refresh",
    response_model=IntegrationRead,
    summary="Refresh an integration's OAuth access token",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def refresh_integration(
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
    if row.status == IntegrationStatus.disconnected:
        raise HTTPException(status_code=409, detail="Integration is not connected.")

    try:
        result = registry.get_connector(row).refresh_token()
    except ConnectorError as e:
        row.status = IntegrationStatus.error
        row.last_error = str(e)
        await session.commit()
        log.warning("connector token refresh failed: %s", e)
        raise HTTPException(
            status_code=502,
            detail="Token refresh failed. Reconnect the integration.",
        ) from e

    if result.access_token:
        row.access_token = crypto.encrypt(result.access_token)
    if result.refresh_token:
        row.refresh_token = crypto.encrypt(result.refresh_token)
    if result.token_expires_at:
        row.token_expires_at = result.token_expires_at
    row.status = IntegrationStatus.connected
    row.last_error = None
    await session.commit()
    await session.refresh(row)

    audit(
        "token_refreshed",
        resource="integration",
        resource_id=str(row.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        meta={"provider": row.provider},
    )
    return IntegrationRead.model_validate(row.__dict__)


@router.get(
    "/api/integrations/{integration_id}/analytics",
    response_model=IntegrationAnalytics,
    summary="Aggregate sync metrics for an integration",
)
async def integration_analytics(
    integration_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> IntegrationAnalytics:
    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )

    agg = (
        await session.execute(
            select(
                func.count(SyncJob.id),
                func.coalesce(func.sum(SyncJob.documents_synced), 0),
                func.coalesce(func.sum(SyncJob.documents_deleted), 0),
                func.coalesce(func.sum(SyncJob.errors), 0),
                func.avg(
                    func.extract("epoch", SyncJob.finished_at)
                    - func.extract("epoch", SyncJob.started_at)
                ),
            ).where(SyncJob.integration_id == row.id)
        )
    ).one()
    total_jobs, docs_synced, docs_deleted, errors_total, avg_seconds = agg

    successful = int(
        await session.scalar(
            select(func.count(SyncJob.id))
            .where(SyncJob.integration_id == row.id)
            .where(SyncJob.status == SyncJobStatus.completed)
        )
        or 0
    )
    failed = int(
        await session.scalar(
            select(func.count(SyncJob.id))
            .where(SyncJob.integration_id == row.id)
            .where(SyncJob.status == SyncJobStatus.failed)
        )
        or 0
    )
    documents_imported = int(
        await session.scalar(
            select(func.count(Document.id))
            .where(Document.integration_id == row.id)
            .where(Document.deleted_at.is_(None))
        )
        or 0
    )

    recent = (
        await session.scalars(
            select(SyncJob)
            .where(SyncJob.integration_id == row.id)
            .order_by(SyncJob.created_at.desc())
            .limit(5)
        )
    ).all()

    return IntegrationAnalytics(
        provider=row.provider,
        status=row.status.value,
        documents_imported=documents_imported,
        total_sync_jobs=int(total_jobs or 0),
        successful_syncs=successful,
        failed_syncs=failed,
        documents_synced_total=int(docs_synced or 0),
        documents_deleted_total=int(docs_deleted or 0),
        errors_total=int(errors_total or 0),
        last_synced_at=row.last_synced_at,
        avg_sync_seconds=round(float(avg_seconds), 2)
        if avg_seconds is not None
        else None,
        recent_jobs=[SyncJobRead.model_validate(j.__dict__) for j in recent],
    )
