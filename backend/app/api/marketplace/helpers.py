"""Marketplace helpers: integration states, ratings, listing/review read models (split from routes.py)."""

from __future__ import annotations

import uuid
from typing import (
    Any,
    Optional,
)
from sqlalchemy import (
    func,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.connectors import registry as connector_registry
from app.database.models.integration import (
    Integration,
    IntegrationStatus,
)
from app.database.models.marketplace import (
    InstallStatus,
    MarketplaceInstallation,
)
from app.database.models.marketplace_review import MarketplaceReview
from app.database.models.user import User
from app.services import marketplace as catalog
from app.services import oauth_service
from app.api.marketplace.schemas import (
    ListingRead,
    RequirementRead,
    ReviewRead,
)


async def _integration_states(
    db: AsyncSession, organization_id: uuid.UUID
) -> dict[str, tuple[str, str]]:
    """Per-provider setup state for this organization, from real rows and config.

    A provider is "connected" only when a live integration row exists. Other
    states come from the connector registry (planned / needs setup / not connected).
    """
    rows = await db.scalars(
        select(Integration.provider)
        .where(Integration.organization_id == organization_id)
        .where(
            Integration.status.in_(
                [IntegrationStatus.connected, IntegrationStatus.syncing]
            )
        )
        .where(Integration.deleted_at.is_(None))
    )
    connected = set(rows.all())
    states: dict[str, tuple[str, str]] = {}
    for spec in connector_registry.list_specs():
        setup = connector_registry.provider_setup_status(
            spec,
            connected=spec.provider in connected,
            oauth_configured=oauth_service.is_configured(spec.provider),
        )
        states[spec.provider] = (spec.name, setup)
    return states


def _requirement_reads(evaluation: catalog.Evaluation) -> list[RequirementRead]:
    return [RequirementRead(**r.as_dict()) for r in evaluation.requirements]


async def _installed_slugs(
    db: AsyncSession, organization_id: uuid.UUID, project_id: uuid.UUID
) -> set[str]:
    rows = await db.scalars(
        select(MarketplaceInstallation.listing_slug)
        .where(MarketplaceInstallation.organization_id == organization_id)
        .where(MarketplaceInstallation.project_id == project_id)
        .where(MarketplaceInstallation.status == InstallStatus.installed)
    )
    return set(rows.all())


async def _ratings_for(
    db: AsyncSession, slugs: Optional[list[str]] = None
) -> dict[str, dict[str, Any]]:
    """Aggregate average rating + review count per listing slug (global)."""
    stmt = select(
        MarketplaceReview.listing_slug,
        func.avg(MarketplaceReview.rating),
        func.count(MarketplaceReview.id),
    ).group_by(MarketplaceReview.listing_slug)
    if slugs:
        stmt = stmt.where(MarketplaceReview.listing_slug.in_(slugs))
    rows = (await db.execute(stmt)).all()
    return {
        slug: {"rating": round(float(avg or 0), 1), "review_count": int(cnt or 0)}
        for slug, avg, cnt in rows
    }


def _to_listing_read(
    item: dict[str, Any],
    installed: set[str],
    ratings: Optional[dict[str, dict[str, Any]]] = None,
    evaluation: Optional[catalog.Evaluation] = None,
) -> ListingRead:
    agg = (ratings or {}).get(item["slug"], {})
    return ListingRead(
        slug=item["slug"],
        name=item["name"],
        category=item["category"],
        summary=item["summary"],
        icon=item["icon"],
        tags=item.get("tags", []),
        author=item["author"],
        featured=bool(item.get("featured")),
        installed=item["slug"] in installed,
        installable=evaluation.installable if evaluation else True,
        requirements=_requirement_reads(evaluation) if evaluation else [],
        rating=agg.get("rating", 0.0),
        review_count=agg.get("review_count", 0),
    )


REVIEW_ANONYMOUS_NAME = "Verified user"


def _author_name(u: Optional[User]) -> str:
    """Public reviewer label. Only a display name the user set is shown.

    Email addresses and text derived from them (such as the local part) are never
    exposed, so a name that looks like an address is treated as not set.
    """
    if u is None:
        return REVIEW_ANONYMOUS_NAME
    name = (getattr(u, "full_name", None) or "").strip()
    if not name or "@" in name:
        return REVIEW_ANONYMOUS_NAME
    return name[:160]


def _to_review_read(
    r: MarketplaceReview, author: str, my_user_id: uuid.UUID
) -> ReviewRead:
    return ReviewRead(
        id=r.id,
        listing_slug=r.listing_slug,
        rating=r.rating,
        title=r.title,
        body=r.body,
        author=author,
        is_mine=(r.user_id == my_user_id),
        created_at=r.created_at,
    )
