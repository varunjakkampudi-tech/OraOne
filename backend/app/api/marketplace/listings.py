"""Marketplace catalogue browsing endpoints (split from routes.py)."""

from __future__ import annotations

from typing import Optional
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)
from app.middleware.project_context import (
    ProjectContext,
    get_current_project,
)
from app.services import marketplace as catalog
from app.api.marketplace.helpers import (
    _installed_slugs,
    _integration_states,
    _ratings_for,
    _to_listing_read,
)
from app.api.marketplace.schemas import (
    ListingDetail,
    ListingRead,
)

router = APIRouter(prefix="/api/marketplace", tags=["marketplace"])


@router.get("/categories")
async def list_categories(
    _ctx: OrgContext = Depends(get_current_organization),
) -> list[dict[str, str]]:
    return catalog.CATEGORIES


@router.get("/listings", response_model=list[ListingRead])
async def list_listings(
    category: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    ctx: OrgContext = Depends(get_current_organization),
    pctx: ProjectContext = Depends(get_current_project),
    db: AsyncSession = Depends(get_db),
) -> list[ListingRead]:
    installed = await _installed_slugs(db, ctx.organization_id, pctx.project_id)
    items = catalog.list_listings(category=category, q=q)
    ratings = await _ratings_for(db, [i["slug"] for i in items])
    states = await _integration_states(db, ctx.organization_id)
    return [
        _to_listing_read(i, installed, ratings, catalog.evaluate_listing(i, states))
        for i in items
    ]


@router.get("/listings/{slug}", response_model=ListingDetail)
async def get_listing(
    slug: str,
    ctx: OrgContext = Depends(get_current_organization),
    pctx: ProjectContext = Depends(get_current_project),
    db: AsyncSession = Depends(get_db),
) -> ListingDetail:
    item = catalog.get_listing(slug)
    if item is None:
        raise HTTPException(status_code=404, detail="Listing not found.")
    installed = await _installed_slugs(db, ctx.organization_id, pctx.project_id)
    ratings = await _ratings_for(db, [slug])
    states = await _integration_states(db, ctx.organization_id)
    base = _to_listing_read(
        item, installed, ratings, catalog.evaluate_listing(item, states)
    )
    return ListingDetail(**base.model_dump(), blueprint=item.get("blueprint", {}))
