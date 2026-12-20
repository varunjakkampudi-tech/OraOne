"""Website API shared helpers (split from routes.py)."""

from __future__ import annotations

from typing import Optional

from fastapi import (
    BackgroundTasks,
    HTTPException,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.crawl_job import (
    CrawlJob,
    CrawlJobStatus,
    CrawlTrigger,
)
from app.database.models.knowledge_base import KnowledgeBase
from app.database.models.website import (
    Website,
    WebsiteStatus,
)
from app.services.website_crawler import run_crawl


# ─────────────────── helpers ───────────────────


def _validate_choice(value, allowed: set, field: str):
    if value is not None and value not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid {field} {value!r}. Allowed: {sorted(allowed)}.",
        )


async def _website_for_org(
    session, *, website_id, organization_id
) -> Optional[Website]:
    return await session.scalar(
        select(Website)
        .where(Website.id == website_id)
        .where(Website.organization_id == organization_id)
        .where(Website.deleted_at.is_(None))
    )


async def _kb_for_org(session, *, kb_id, organization_id) -> Optional[KnowledgeBase]:
    return await session.scalar(
        select(KnowledgeBase)
        .where(KnowledgeBase.id == kb_id)
        .where(KnowledgeBase.organization_id == organization_id)
        .where(KnowledgeBase.deleted_at.is_(None))
    )


async def _start_crawl(
    session: AsyncSession,
    website: Website,
    background: BackgroundTasks,
    *,
    trigger: str = CrawlTrigger.manual,
) -> CrawlJob:
    job = CrawlJob(
        website_id=website.id,
        organization_id=website.organization_id,
        status=CrawlJobStatus.queued,
        trigger=trigger,
    )
    session.add(job)
    website.status = WebsiteStatus.crawling
    website.error = None
    await session.commit()
    await session.refresh(job)
    background.add_task(run_crawl, job.id)
    return job
