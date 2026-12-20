"""Website crawl-control endpoints (split from routes.py)."""

from __future__ import annotations

import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    status,
)
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.crawl_frontier import CrawlFrontier, FrontierStatus
from app.database.models.crawl_job import (
    CrawlJob,
    CrawlJobStatus,
)
from app.database.models.website import (
    WebsiteStatus,
)
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)
from app.core.permissions import Permission
from app.middleware.org_context import require_permission
from app.schemas.website import (
    CrawlJobRead,
    WebsiteRead,
)
from app.services.website_crawler import run_crawl

from app.api.websites.helpers import _start_crawl, _website_for_org

router = APIRouter(tags=["websites"])

# ─────────────────── crawl control ───────────────────


@router.post(
    "/api/websites/{website_id}/crawl",
    response_model=CrawlJobRead,
    summary="Start a crawl",
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def crawl_website(
    website_id: uuid.UUID,
    background: BackgroundTasks,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> CrawlJobRead:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )
    if website.status == WebsiteStatus.crawling:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="A crawl is already running."
        )
    job = await _start_crawl(session, website, background)
    return CrawlJobRead.model_validate(job)


@router.post(
    "/api/websites/{website_id}/recrawl",
    response_model=CrawlJobRead,
    summary="Force re-crawl",
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def recrawl_website(
    website_id: uuid.UUID,
    background: BackgroundTasks,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> CrawlJobRead:
    return await crawl_website(website_id, background, ctx, session)


@router.post(
    "/api/websites/{website_id}/pause",
    response_model=WebsiteRead,
    summary="Pause a website",
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def pause_website(
    website_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WebsiteRead:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )
    website.status = WebsiteStatus.paused
    website.next_crawl_at = None
    # Signal any in-flight crawl to stop cooperatively (frontier is preserved
    # so the crawl can be resumed exactly where it left off).
    await session.execute(
        update(CrawlJob)
        .where(CrawlJob.website_id == website.id)
        .where(CrawlJob.status.in_((CrawlJobStatus.queued, CrawlJobStatus.crawling)))
        .values(status=CrawlJobStatus.paused)
    )
    await session.commit()
    await session.refresh(website)
    return WebsiteRead.model_validate(website)


@router.post(
    "/api/websites/{website_id}/resume",
    response_model=WebsiteRead,
    summary="Resume a website",
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def resume_website(
    website_id: uuid.UUID,
    background: BackgroundTasks,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WebsiteRead:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )

    # If a paused job still has un-fetched URLs in its frontier, resume it in
    # place rather than starting a fresh crawl.
    paused_job = await session.scalar(
        select(CrawlJob)
        .where(CrawlJob.website_id == website.id)
        .where(CrawlJob.status == CrawlJobStatus.paused)
        .order_by(CrawlJob.created_at.desc())
    )
    if paused_job is not None:
        pending = await session.scalar(
            select(func.count())
            .select_from(CrawlFrontier)
            .where(CrawlFrontier.job_id == paused_job.id)
            .where(
                CrawlFrontier.status.in_(
                    (FrontierStatus.pending, FrontierStatus.claimed)
                )
            )
        )
        if pending:
            paused_job.status = CrawlJobStatus.queued
            website.status = WebsiteStatus.crawling
            website.error = None
            await session.commit()
            await session.refresh(website)
            background.add_task(run_crawl, paused_job.id)
            return WebsiteRead.model_validate(website)

    website.status = (
        WebsiteStatus.ready if website.pages_count else WebsiteStatus.pending
    )
    await session.commit()
    await session.refresh(website)
    return WebsiteRead.model_validate(website)


@router.post(
    "/api/websites/{website_id}/cancel",
    response_model=WebsiteRead,
    summary="Cancel a running crawl",
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def cancel_website(
    website_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WebsiteRead:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )
    # Stop the active crawl; the engine drains and finalises as cancelled.
    await session.execute(
        update(CrawlJob)
        .where(CrawlJob.website_id == website.id)
        .where(
            CrawlJob.status.in_(
                (CrawlJobStatus.queued, CrawlJobStatus.crawling, CrawlJobStatus.paused)
            )
        )
        .values(status=CrawlJobStatus.cancelled)
    )
    website.status = (
        WebsiteStatus.ready if website.pages_count else WebsiteStatus.pending
    )
    await session.commit()
    await session.refresh(website)
    return WebsiteRead.model_validate(website)
