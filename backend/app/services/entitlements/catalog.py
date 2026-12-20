"""Entitlement engine: product catalog seeding and administration."""

from __future__ import annotations

from typing import (
    Any,
    Optional,
)
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.product import (
    Product,
    ProductStatus,
    ProductVisibility,
)
from app.database.rls import (
    RLSContext,
    scoped_rls_context,
)

from app.services.entitlements.common import (
    log,
    _DEFAULT_PRODUCTS,
    invalidate_all,
    _HTTP,
)


# --------------------------------------------------------------------------- #
# Product catalog                                                              #
# --------------------------------------------------------------------------- #
async def _seed_missing_products(session: AsyncSession) -> None:
    """Ensure every default product exists (idempotent).

    ``products`` is service-write-only under RLS stage 3; seed inside a
    reason-logged scoped service context that restores the caller's pin.
    """
    async with scoped_rls_context(
        session, RLSContext(service_bypass=True), reason="product_catalogue_seed"
    ):
        await _seed_missing_products_inner(session)


async def _seed_missing_products_inner(session: AsyncSession) -> None:
    rows = (await session.scalars(select(Product))).all()
    by_key = {p.key: p for p in rows}
    created = False
    for spec in _DEFAULT_PRODUCTS:
        if spec["key"] not in by_key:
            session.add(
                Product(
                    key=spec["key"],
                    slug=spec["slug"],
                    name=spec["name"],
                    display_name=spec["display_name"],
                    description=spec["description"],
                    icon=spec["icon"],
                    route_prefix=spec["route_prefix"],
                    documentation_url=spec["documentation_url"],
                    status=ProductStatus.GA,
                    visibility=ProductVisibility.VISIBLE,
                    version=spec["version"],
                    default_features=spec["default_features"],
                    default_enabled=spec["default_enabled"],
                    sort_order=spec["sort_order"],
                )
            )
            created = True
    if created:
        try:
            await session.commit()
            invalidate_all()
        except Exception as e:  # pragma: no cover — race with a concurrent seed
            await session.rollback()
            log.warning("product seed commit failed: %s", e)


async def list_products(session: AsyncSession) -> list[Product]:
    """Return the full product catalog, seeding defaults on first use."""
    await _seed_missing_products(session)
    rows = (
        await session.scalars(select(Product).order_by(Product.sort_order, Product.key))
    ).all()
    return list(rows)


async def get_product(session: AsyncSession, key: str) -> Optional[Product]:
    return await session.scalar(select(Product).where(Product.key == key))


def product_to_dict(p: Product) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "key": p.key,
        "slug": p.slug,
        "name": p.name,
        "display_name": p.display_name,
        "description": p.description or "",
        "icon": p.icon,
        "route_prefix": p.route_prefix,
        "documentation_url": p.documentation_url,
        "status": p.status,
        "visibility": p.visibility,
        "version": p.version,
        "release_notes": p.release_notes or "",
        "default_features": list(p.default_features or []),
        "default_enabled": bool(p.default_enabled),
        "sort_order": int(p.sort_order),
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


async def set_product(
    session: AsyncSession,
    key: str,
    *,
    status: Optional[str] = None,
    visibility: Optional[str] = None,
    version: Optional[str] = None,
    release_notes: Optional[str] = None,
    default_enabled: Optional[bool] = None,
    display_name: Optional[str] = None,
    description: Optional[str] = None,
    icon: Optional[str] = None,
    documentation_url: Optional[str] = None,
    sort_order: Optional[int] = None,
) -> Optional[dict[str, Any]]:
    """Update a product's platform-level launch state.

    Returns a dict ``{"before": {...}, "after": {...}}`` for audit diffing, or
    ``None`` if the product key is unknown.
    """
    await _seed_missing_products(session)
    product = await get_product(session, key)
    if product is None:
        return None

    before = product_to_dict(product)

    if status is not None:
        if status not in ProductStatus.ALL:
            raise HTTPException(
                status_code=_HTTP.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid status '{status}'. Allowed: {list(ProductStatus.ALL)}",
            )
        product.status = status
    if visibility is not None:
        if visibility not in ProductVisibility.ALL:
            raise HTTPException(
                status_code=_HTTP.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Invalid visibility '{visibility}'. "
                    f"Allowed: {list(ProductVisibility.ALL)}"
                ),
            )
        product.visibility = visibility
    if version is not None:
        product.version = version.strip()[:40] or product.version
    if release_notes is not None:
        product.release_notes = release_notes
    if default_enabled is not None:
        product.default_enabled = bool(default_enabled)
    if display_name is not None:
        product.display_name = display_name.strip()[:160] or product.display_name
    if description is not None:
        product.description = description[:500]
    if icon is not None:
        product.icon = icon.strip()[:60] or None
    if documentation_url is not None:
        product.documentation_url = documentation_url.strip()[:500] or None
    if sort_order is not None:
        product.sort_order = int(sort_order)

    await session.commit()
    await session.refresh(product)
    # A product change affects every org's snapshot.
    invalidate_all()
    return {"before": before, "after": product_to_dict(product)}
