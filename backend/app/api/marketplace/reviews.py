"""Marketplace review endpoints (split from routes.py)."""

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
from sqlalchemy import (
    desc,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.marketplace_review import MarketplaceReview
from app.database.models.user import User
from app.core.permissions import Permission
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)
from app.services import marketplace as catalog
from app.services.audit import audit
from app.services.authorization import require_permission
from app.api.marketplace.helpers import (
    _author_name,
    _to_review_read,
)
from app.api.marketplace.schemas import (
    ReviewCreate,
    ReviewListResponse,
    ReviewRead,
)

router = APIRouter(prefix="/api/marketplace", tags=["marketplace"])


@router.get("/listings/{slug}/reviews", response_model=ReviewListResponse)
async def list_reviews(
    slug: str,
    ctx: OrgContext = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db),
) -> ReviewListResponse:
    if catalog.get_listing(slug) is None:
        raise HTTPException(status_code=404, detail="Listing not found.")

    # Reviews are written per organization, so the list only shows this organization's reviews.
    rows = (
        await db.scalars(
            select(MarketplaceReview)
            .where(MarketplaceReview.organization_id == ctx.organization_id)
            .where(MarketplaceReview.listing_slug == slug)
            .order_by(desc(MarketplaceReview.created_at))
            .limit(100)
        )
    ).all()

    user_ids = list({r.user_id for r in rows})
    directory: dict[uuid.UUID, User] = {}
    if user_ids:
        users = (await db.scalars(select(User).where(User.id.in_(user_ids)))).all()
        directory = {u.id: u for u in users}

    distribution = {i: 0 for i in range(1, 6)}
    total = 0
    reviews: list[ReviewRead] = []
    mine: Optional[ReviewRead] = None
    for r in rows:
        distribution[r.rating] = distribution.get(r.rating, 0) + 1
        total += r.rating
        rr = _to_review_read(r, _author_name(directory.get(r.user_id)), ctx.user_id)
        reviews.append(rr)
        if rr.is_mine:
            mine = rr

    count = len(rows)
    average = round(total / count, 1) if count else 0.0
    return ReviewListResponse(
        average=average,
        count=count,
        distribution=distribution,
        my_review=mine,
        reviews=reviews,
    )


@router.put(
    "/listings/{slug}/reviews",
    response_model=ReviewRead,
    status_code=status.HTTP_200_OK,
)
async def upsert_review(
    slug: str,
    payload: ReviewCreate,
    ctx: OrgContext = Depends(require_permission(Permission.AGENTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> ReviewRead:
    if catalog.get_listing(slug) is None:
        raise HTTPException(status_code=404, detail="Listing not found.")

    row = await db.scalar(
        select(MarketplaceReview)
        .where(MarketplaceReview.organization_id == ctx.organization_id)
        .where(MarketplaceReview.user_id == ctx.user_id)
        .where(MarketplaceReview.listing_slug == slug)
    )
    if row is None:
        row = MarketplaceReview(
            organization_id=ctx.organization_id,
            user_id=ctx.user_id,
            listing_slug=slug,
            rating=payload.rating,
            title=payload.title,
            body=payload.body,
        )
        db.add(row)
        action = "create"
    else:
        row.rating = payload.rating
        row.title = payload.title
        row.body = payload.body
        action = "update"
    await db.commit()
    await db.refresh(row)

    user = await db.get(User, ctx.user_id)
    audit(
        action,
        resource="marketplace_review",
        resource_id=slug,
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        meta={"rating": payload.rating},
    )
    return _to_review_read(row, _author_name(user), ctx.user_id)


@router.delete(
    "/listings/{slug}/reviews",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_review(
    slug: str,
    ctx: OrgContext = Depends(require_permission(Permission.AGENTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await db.scalar(
        select(MarketplaceReview)
        .where(MarketplaceReview.organization_id == ctx.organization_id)
        .where(MarketplaceReview.user_id == ctx.user_id)
        .where(MarketplaceReview.listing_slug == slug)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Review not found.")
    await db.delete(row)
    await db.commit()
    audit(
        "delete",
        resource="marketplace_review",
        resource_id=slug,
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
