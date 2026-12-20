"""Website pages/jobs/analytics endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.crawl_job import (
    CrawlJob,
    CrawlLog,
)
from app.database.models.website_page import PageStatus, WebsitePage
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)
from app.schemas.website import (
    CrawlJobListResponse,
    CrawlJobRead,
    CrawlLogListResponse,
    CrawlLogRead,
    WebsiteAnalytics,
    WebsitePageDetail,
    WebsitePageListResponse,
    WebsitePageRead,
)

from app.api.websites.helpers import _website_for_org

router = APIRouter(tags=["websites"])

# ─────────────────── pages ───────────────────


@router.get(
    "/api/websites/{website_id}/pages",
    response_model=WebsitePageListResponse,
    summary="List crawled pages",
)
async def list_pages(
    website_id: uuid.UUID,
    q: Optional[str] = Query(default=None, max_length=200),
    classification: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WebsitePageListResponse:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )
    base = (
        select(WebsitePage)
        .where(WebsitePage.website_id == website.id)
        .where(WebsitePage.status != PageStatus.deleted)
    )
    if q:
        like = f"%{q}%"
        base = base.where(
            or_(WebsitePage.url.ilike(like), WebsitePage.title.ilike(like))
        )
    if classification:
        base = base.where(WebsitePage.classification == classification)
    total = int(
        await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    )
    rows = (
        await session.scalars(
            base.order_by(asc(WebsitePage.depth), asc(WebsitePage.url))
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return WebsitePageListResponse(
        items=[WebsitePageRead.model_validate(p) for p in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/api/websites/{website_id}/pages/{page_id}",
    response_model=WebsitePageDetail,
    summary="Get a page (with markdown)",
)
async def get_page(
    website_id: uuid.UUID,
    page_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WebsitePageDetail:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )
    page = await session.scalar(
        select(WebsitePage)
        .where(WebsitePage.id == page_id)
        .where(WebsitePage.website_id == website.id)
    )
    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Page not found."
        )
    return WebsitePageDetail.model_validate(page)


# ─────────────────── jobs & logs ───────────────────


@router.get(
    "/api/websites/{website_id}/jobs",
    response_model=CrawlJobListResponse,
    summary="List crawl jobs",
)
async def list_jobs(
    website_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> CrawlJobListResponse:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )
    base = select(CrawlJob).where(CrawlJob.website_id == website.id)
    total = int(
        await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    )
    rows = (
        await session.scalars(
            base.order_by(desc(CrawlJob.created_at)).limit(limit).offset(offset)
        )
    ).all()
    return CrawlJobListResponse(
        items=[CrawlJobRead.model_validate(j) for j in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/api/websites/{website_id}/jobs/{job_id}/logs",
    response_model=CrawlLogListResponse,
    summary="Crawl logs for a job",
)
async def list_job_logs(
    website_id: uuid.UUID,
    job_id: uuid.UUID,
    level: Optional[str] = Query(default=None, description="info | warn | error"),
    limit: int = Query(default=200, ge=1, le=1000),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> CrawlLogListResponse:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )
    base = (
        select(CrawlLog)
        .where(CrawlLog.job_id == job_id)
        .where(CrawlLog.website_id == website.id)
    )
    if level:
        base = base.where(CrawlLog.level == level)
    total = int(
        await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    )
    rows = (
        await session.scalars(base.order_by(asc(CrawlLog.created_at)).limit(limit))
    ).all()
    return CrawlLogListResponse(
        items=[CrawlLogRead.model_validate(x) for x in rows],
        total=total,
    )


# ─────────────────── analytics ───────────────────


@router.get(
    "/api/websites/{website_id}/analytics",
    response_model=WebsiteAnalytics,
    summary="Website coverage analytics",
)
async def website_analytics(
    website_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> WebsiteAnalytics:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )

    indexed = int(
        await session.scalar(
            select(func.count(WebsitePage.id))
            .where(WebsitePage.website_id == website.id)
            .where(WebsitePage.status == PageStatus.crawled)
        )
        or 0
    )
    failed = int(
        await session.scalar(
            select(func.count(WebsitePage.id))
            .where(WebsitePage.website_id == website.id)
            .where(WebsitePage.status == PageStatus.failed)
        )
        or 0
    )
    skipped = int(
        await session.scalar(
            select(func.count(WebsitePage.id))
            .where(WebsitePage.website_id == website.id)
            .where(WebsitePage.status == PageStatus.skipped)
        )
        or 0
    )
    chunks_total = int(
        await session.scalar(
            select(func.coalesce(func.sum(WebsitePage.chunk_count), 0))
            .where(WebsitePage.website_id == website.id)
            .where(WebsitePage.status != PageStatus.deleted)
        )
        or 0
    )
    words_total = int(
        await session.scalar(
            select(func.coalesce(func.sum(WebsitePage.word_count), 0))
            .where(WebsitePage.website_id == website.id)
            .where(WebsitePage.status != PageStatus.deleted)
        )
        or 0
    )
    class_rows = (
        await session.execute(
            select(WebsitePage.classification, func.count(WebsitePage.id))
            .where(WebsitePage.website_id == website.id)
            .where(WebsitePage.status != PageStatus.deleted)
            .group_by(WebsitePage.classification)
        )
    ).all()
    by_classification = {(c or "other"): int(n) for c, n in class_rows}

    last_job = await session.scalar(
        select(CrawlJob)
        .where(CrawlJob.website_id == website.id)
        .order_by(desc(CrawlJob.created_at))
        .limit(1)
    )

    return WebsiteAnalytics(
        website_id=website.id,
        status=website.status,
        pages_total=indexed + failed + skipped,
        pages_indexed=indexed,
        pages_failed=failed,
        pages_skipped=skipped,
        chunks_total=chunks_total,
        word_count_total=words_total,
        by_classification=by_classification,
        last_crawled_at=website.last_crawled_at,
        next_crawl_at=website.next_crawl_at,
        last_job=CrawlJobRead.model_validate(last_job) if last_job else None,
    )
