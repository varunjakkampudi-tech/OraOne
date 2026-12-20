"""Website CRUD endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
from typing import Optional
from urllib.parse import urlparse

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Response,
    status,
)
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.document_chunk import DocumentChunk
from app.database.models.website import (
    CrawlFrequency,
    CrawlMode,
    Website,
    WebsiteStatus,
)
from app.database.models.website_page import WebsitePage
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_role,
)
from app.core.permissions import Permission
from app.middleware.org_context import require_permission
from app.middleware.project_context import ProjectContext, get_current_project
from app.schemas.website import (
    WebsiteCreate,
    WebsiteListResponse,
    WebsiteRead,
    WebsiteUpdate,
)
from app.services.audit import audit
from app.services.website_crawler import URLValidationError, validate_url

from app.api.websites.helpers import (
    _kb_for_org,
    _start_crawl,
    _validate_choice,
    _website_for_org,
)

router = APIRouter(tags=["websites"])

# ─────────────────── Websites CRUD ───────────────────


@router.post(
    "/api/websites",
    response_model=WebsiteRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a website and (optionally) start crawling",
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def create_website(
    payload: WebsiteCreate,
    background: BackgroundTasks,
    start: bool = Query(default=True, description="Start an initial crawl immediately"),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> WebsiteRead:
    ctx = pctx.org
    _validate_choice(payload.crawl_mode, CrawlMode.ALL, "crawl_mode")
    _validate_choice(payload.crawl_frequency, CrawlFrequency.ALL, "crawl_frequency")

    try:
        base_url = validate_url(payload.base_url)
    except URLValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        ) from e

    kb = await _kb_for_org(
        session, kb_id=payload.knowledge_base_id, organization_id=ctx.organization_id
    )
    if kb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found."
        )

    name = (payload.name or "").strip() or (urlparse(base_url).hostname or base_url)
    website = Website(
        organization_id=ctx.organization_id,
        project_id=pctx.project_id,
        knowledge_base_id=kb.id,
        name=name[:200],
        base_url=base_url,
        status=WebsiteStatus.pending,
        crawl_mode=payload.crawl_mode,
        max_depth=payload.max_depth,
        max_pages=payload.max_pages,
        crawl_frequency=payload.crawl_frequency,
        respect_robots=payload.respect_robots,
        render_js=payload.render_js,
        crawl_delay_ms=payload.crawl_delay_ms,
        max_concurrency=payload.max_concurrency,
        include_paths=payload.include_paths,
        exclude_paths=payload.exclude_paths,
        allowed_domains=payload.allowed_domains,
        auth_config=payload.auth_config,
    )
    session.add(website)
    await session.commit()
    await session.refresh(website)

    audit(
        "create",
        resource="website",
        resource_id=str(website.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after={"base_url": website.base_url, "crawl_mode": website.crawl_mode},
    )

    if start:
        await _start_crawl(session, website, background)
        await session.refresh(website)

    return WebsiteRead.model_validate(website)


@router.get(
    "/api/websites", response_model=WebsiteListResponse, summary="List websites"
)
async def list_websites(
    q: Optional[str] = Query(default=None, max_length=200),
    status_: Optional[str] = Query(default=None, alias="status"),
    knowledge_base_id: Optional[uuid.UUID] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> WebsiteListResponse:
    ctx = pctx.org
    base = (
        select(Website)
        .where(Website.organization_id == ctx.organization_id)
        .where(Website.project_id == pctx.project_id)
        .where(Website.deleted_at.is_(None))
    )
    if q:
        like = f"%{q}%"
        base = base.where(or_(Website.name.ilike(like), Website.base_url.ilike(like)))
    if status_:
        base = base.where(Website.status == status_)
    if knowledge_base_id:
        base = base.where(Website.knowledge_base_id == knowledge_base_id)

    total = int(
        await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    )
    rows = (
        await session.scalars(
            base.order_by(desc(Website.created_at)).limit(limit).offset(offset)
        )
    ).all()
    return WebsiteListResponse(
        items=[WebsiteRead.model_validate(w) for w in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/api/websites/{website_id}", response_model=WebsiteRead, summary="Get a website"
)
async def get_website(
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
    return WebsiteRead.model_validate(website)


@router.put(
    "/api/websites/{website_id}",
    response_model=WebsiteRead,
    summary="Update a website",
    dependencies=[Depends(require_permission(Permission.KB_WRITE))],
)
async def update_website(
    website_id: uuid.UUID,
    payload: WebsiteUpdate,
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

    _validate_choice(payload.crawl_mode, CrawlMode.ALL, "crawl_mode")
    _validate_choice(payload.crawl_frequency, CrawlFrequency.ALL, "crawl_frequency")

    data = payload.model_dump(exclude_unset=True)
    for field_name, value in data.items():
        setattr(website, field_name, value)
    await session.commit()
    await session.refresh(website)

    audit(
        "update",
        resource="website",
        resource_id=str(website.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after=data,
    )
    return WebsiteRead.model_validate(website)


@router.delete(
    "/api/websites/{website_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a website (owner/admin)",
)
async def delete_website(
    website_id: uuid.UUID,
    ctx: OrgContext = Depends(require_role("owner", "admin")),
    session: AsyncSession = Depends(get_db),
) -> Response:
    website = await _website_for_org(
        session, website_id=website_id, organization_id=ctx.organization_id
    )
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found."
        )

    from datetime import datetime, timezone

    # remove the website's chunks from search, then soft-delete
    page_ids = (
        await session.scalars(
            select(WebsitePage.id).where(WebsitePage.website_id == website.id)
        )
    ).all()
    if page_ids:
        from sqlalchemy import delete as sa_delete

        await session.execute(
            sa_delete(DocumentChunk).where(DocumentChunk.website_page_id.in_(page_ids))
        )
    website.deleted_at = datetime.now(timezone.utc)
    website.status = WebsiteStatus.paused
    await session.commit()

    audit(
        "delete",
        resource="website",
        resource_id=str(website.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
