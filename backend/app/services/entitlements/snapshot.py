"""Entitlement engine: resolved snapshot, caching and access requests."""

from __future__ import annotations

import uuid
from typing import (
    Any,
    Optional,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.middleware.org_context import OrgContext
from app.services import metrics

from app.services.entitlements.common import (
    _cache_get,
    _cache_set,
)
from app.services.entitlements.resolution import get_org_products
from app.services.entitlements.features import evaluate_features


# --------------------------------------------------------------------------- #
# Snapshot (single resolution path) + cache                                    #
# --------------------------------------------------------------------------- #
async def _build_snapshot(
    session: AsyncSession, organization_id: uuid.UUID
) -> dict[str, Any]:
    detailed = await get_org_products(session, organization_id)
    products = {p["key"]: p["enabled"] for p in detailed}
    maintenance = {p["key"]: p["maintenance"] for p in detailed}
    statuses = {p["key"]: p["status"] for p in detailed}
    features = await evaluate_features(
        session, organization_id, product_enabled=products
    )
    return {
        "products": products,
        "maintenance": maintenance,
        "statuses": statuses,
        "features": features,
        "catalog": [
            {
                "key": p["key"],
                "slug": p["slug"],
                "name": p["display_name"] or p["name"],
                "description": p["description"],
                "icon": p["icon"],
                "route_prefix": p["route_prefix"],
                "documentation_url": p["documentation_url"],
                "version": p["version"],
                "status": p["status"],
                "visibility": p["visibility"],
                "enabled": p["enabled"],
                "maintenance": p["maintenance"],
                "coming_soon": p["coming_soon"],
                "beta": p["beta"],
                "preview": p["preview"],
                "deprecated": p["deprecated"],
            }
            for p in detailed
        ],
    }


async def get_cached_snapshot(
    session: AsyncSession, organization_id: uuid.UUID
) -> dict[str, Any]:
    """Return the org's entitlement snapshot, served from the TTL cache."""
    cached = _cache_get(organization_id)
    if cached is not None:
        metrics.inc("entitlement_cache_hits_total")
        return cached
    metrics.inc("entitlement_cache_misses_total")
    snapshot = await _build_snapshot(session, organization_id)
    _cache_set(organization_id, snapshot)
    return snapshot


async def entitlements_snapshot(
    session: AsyncSession, organization_id: uuid.UUID
) -> dict[str, Any]:
    """Public snapshot for the frontend (cached)."""
    return await get_cached_snapshot(session, organization_id)


# --------------------------------------------------------------------------- #
# Access-request records (for the "Request Access" CTA)                         #
# --------------------------------------------------------------------------- #
async def record_access_request(
    session: AsyncSession,
    ctx: OrgContext,
    product_key: str,
    *,
    reason: Optional[str] = None,
) -> dict[str, Any]:
    """Persist an audit trail for a customer requesting a product.

    Kept intentionally lightweight — it emits an audit record (see the caller)
    and returns a confirmation payload. No new table is introduced.
    """
    return {
        "product_key": product_key,
        "organization_id": str(ctx.organization_id),
        "user_id": str(ctx.user_id),
        "reason": (reason or "").strip()[:500] or None,
        "status": "received",
    }
