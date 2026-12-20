"""Sync trigger, provider browsing and selective-sync endpoints."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import (
    BackgroundTasks,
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
from app.database.models.document import Document
from app.database.models.document_chunk import DocumentChunk
from app.database.models.integration import (
    Integration,
    IntegrationStatus,
)
from app.database.models.integration_document import (
    IntegrationDocStatus,
    IntegrationDocument,
)
from app.database.models.sync_job import (
    SyncJob,
    SyncJobStatus,
    SyncTrigger,
)
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_role,
)
from app.schemas.integrations import (
    BrowseResponse,
    SelectionPayload,
    SyncedItemRead,
    SyncedItemsResponse,
    SyncJobRead,
)
from app.services.audit import audit
from app.services.sync_service import run_sync


@router.post(
    "/api/integrations/{integration_id}/sync",
    response_model=SyncJobRead,
    summary="Trigger a sync for an integration",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def trigger_sync(
    integration_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> SyncJobRead:
    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )
    if row.status == IntegrationStatus.disconnected:
        raise HTTPException(status_code=409, detail="Integration is not connected.")
    spec = registry.get_spec(row.provider)
    if spec is None or not spec.sync_available:
        name = spec.name if spec else row.provider
        raise HTTPException(
            status_code=409,
            detail=f"Sync for {name} is planned and not available yet. Nothing was synced.",
        )

    job = SyncJob(
        integration_id=row.id,
        organization_id=ctx.organization_id,
        status=SyncJobStatus.queued,
        trigger=SyncTrigger.manual,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)

    background_tasks.add_task(
        run_sync, row.id, trigger=SyncTrigger.manual, job_id=job.id
    )
    audit(
        "sync_triggered",
        resource="integration",
        resource_id=str(row.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        meta={"provider": row.provider, "job_id": str(job.id)},
    )
    return SyncJobRead.model_validate(job.__dict__)


@router.get(
    "/api/integrations/{integration_id}/browse",
    response_model=BrowseResponse,
    summary="Browse folders/files in the provider for the file-picker",
)
async def browse_integration(
    integration_id: uuid.UUID,
    parent: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    recent: bool = Query(default=False),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> BrowseResponse:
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
        result = registry.get_connector(row).browse(
            parent_id=parent, query=q, recent=recent
        )
    except ConnectorError as e:
        log.warning("connector browse failed: %s", e)
        raise HTTPException(
            status_code=502,
            detail="The integration provider could not be reached. Try again.",
        ) from e
    return BrowseResponse(**result)


@router.get(
    "/api/integrations/{integration_id}/selection",
    response_model=SelectionPayload,
    summary="Get the current sync selection (scope) for an integration",
)
async def get_selection(
    integration_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> SelectionPayload:
    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )
    selection = (row.config or {}).get("selection")
    if not selection:
        return SelectionPayload()
    return SelectionPayload.model_validate(selection)


@router.put(
    "/api/integrations/{integration_id}/selection",
    response_model=SelectionPayload,
    summary="Set the sync selection (folders/files + filters)",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def set_selection(
    integration_id: uuid.UUID,
    payload: SelectionPayload,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> SelectionPayload:
    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )

    # "Quick" mode = recent files only; encode as a recent_days window.
    if payload.mode == "quick" and not payload.options.recent_days:
        payload.options.recent_days = 30

    selection = payload.model_dump()
    row.config = {**(row.config or {}), "selection": selection}

    # Seed the manifest with the explicitly chosen folders/files so the
    # "Synced Items" UI shows them immediately (status=pending until synced).
    await _seed_manifest(session, row, payload, organization_id=ctx.organization_id)

    await session.commit()
    audit(
        "selection_updated",
        resource="integration",
        resource_id=str(row.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        meta={
            "provider": row.provider,
            "mode": payload.mode,
            "folders": len(payload.folders),
            "files": len(payload.files),
        },
    )
    return payload


@router.get(
    "/api/integrations/{integration_id}/items",
    response_model=SyncedItemsResponse,
    summary="List the resolved synced items (manifest) for an integration",
)
async def list_synced_items(
    integration_id: uuid.UUID,
    limit: int = Query(default=200, ge=1, le=1000),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> SyncedItemsResponse:
    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )
    total = int(
        await session.scalar(
            select(func.count(IntegrationDocument.id)).where(
                IntegrationDocument.integration_id == row.id
            )
        )
        or 0
    )
    rows = (
        await session.scalars(
            select(IntegrationDocument)
            .where(IntegrationDocument.integration_id == row.id)
            .order_by(
                IntegrationDocument.is_folder.desc(),
                IntegrationDocument.name.asc(),
            )
            .limit(limit)
        )
    ).all()
    selection = (row.config or {}).get("selection")
    return SyncedItemsResponse(
        items=[SyncedItemRead.model_validate(r) for r in rows],
        total=total,
        selection=SelectionPayload.model_validate(selection) if selection else None,
    )


@router.post(
    "/api/integrations/{integration_id}/items/remove",
    status_code=status.HTTP_200_OK,
    summary="Deselect synced items and purge their KB documents",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def remove_synced_items(
    integration_id: uuid.UUID,
    payload: dict,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
):
    from datetime import datetime, timezone

    row = await _integration_for_org(
        session, integration_id=integration_id, organization_id=ctx.organization_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found."
        )

    external_ids = [str(x) for x in (payload.get("external_ids") or [])]
    if not external_ids:
        raise HTTPException(status_code=422, detail="external_ids is required.")

    manifest_rows = (
        await session.scalars(
            select(IntegrationDocument)
            .where(IntegrationDocument.integration_id == row.id)
            .where(IntegrationDocument.external_id.in_(external_ids))
        )
    ).all()

    removed = 0
    for item in manifest_rows:
        if item.document_id is not None:
            # Tenant-scoped lookup: the document must belong to this org.
            doc = await session.scalar(
                select(Document)
                .where(Document.id == item.document_id)
                .where(Document.organization_id == ctx.organization_id)
            )
            if doc is not None:
                await session.execute(
                    delete(DocumentChunk).where(DocumentChunk.document_id == doc.id)
                )
                if doc.deleted_at is None:
                    doc.deleted_at = datetime.now(timezone.utc)
                    removed += 1
        item.selected = False
        item.status = IntegrationDocStatus.removed

    # Prune the deselected ids from the stored selection scope.
    selection = (row.config or {}).get("selection")
    if selection:
        drop = set(external_ids)
        for key in ("folders", "files"):
            kept = [
                ref
                for ref in (selection.get(key) or [])
                if (ref.get("external_id") if isinstance(ref, dict) else ref)
                not in drop
            ]
            selection[key] = kept
        row.config = {**(row.config or {}), "selection": selection}

    await session.commit()
    audit(
        "items_removed",
        resource="integration",
        resource_id=str(row.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        meta={"provider": row.provider, "documents_removed": removed},
    )
    return {"detail": "Items removed.", "documents_removed": removed}


async def _seed_manifest(
    session: AsyncSession,
    integration: Integration,
    payload: SelectionPayload,
    *,
    organization_id: uuid.UUID,
) -> None:
    """Upsert manifest rows for the explicitly selected folders/files."""
    existing = {
        r.external_id: r
        for r in (
            await session.scalars(
                select(IntegrationDocument).where(
                    IntegrationDocument.integration_id == integration.id
                )
            )
        ).all()
    }
    chosen: set[str] = set()

    def _upsert(ref, *, is_folder: bool) -> None:
        chosen.add(ref.external_id)
        item = existing.get(ref.external_id)
        if item is None:
            session.add(
                IntegrationDocument(
                    integration_id=integration.id,
                    organization_id=organization_id,
                    external_id=ref.external_id,
                    name=ref.name or ref.external_id,
                    mime_type=ref.mime_type,
                    path=ref.path,
                    is_folder=is_folder,
                    selected=True,
                    status=IntegrationDocStatus.pending,
                )
            )
        else:
            item.selected = True
            item.is_folder = is_folder
            if ref.name:
                item.name = ref.name
            if ref.path:
                item.path = ref.path
            if item.status == IntegrationDocStatus.removed:
                item.status = IntegrationDocStatus.pending

    for folder in payload.folders:
        _upsert(folder, is_folder=True)
    for f in payload.files:
        _upsert(f, is_folder=False)

    # Deselect manifest rows that the user removed from the explicit scope
    # (resolved child files are reconciled later by the sync run).
    for ext_id, item in existing.items():
        if item.external_id not in chosen and item.external_id in {
            *(fr.external_id for fr in payload.folders),
            *(fl.external_id for fl in payload.files),
        }:
            item.selected = False
