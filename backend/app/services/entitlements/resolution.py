"""Entitlement engine: effective per-org product resolution and overview."""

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
from app.database.models.organization_entitlement import OrganizationEntitlement
from app.database.models.product import ProductStatus

from app.services.entitlements.common import invalidate_org
from app.services.entitlements.catalog import (
    list_products,
    product_to_dict,
)


# --------------------------------------------------------------------------- #
# Effective resolution (pure functions — unit-testable, no DB)                 #
# --------------------------------------------------------------------------- #
def status_is_usable(status_value: str) -> bool:
    """Whether a product in this lifecycle status may be used by an entitled org."""
    return status_value in ProductStatus.USABLE


def _effective_product_enabled(
    status_value: str, default_enabled: bool, override_enabled: Optional[bool]
) -> bool:
    """Resolve whether a product is usable for an org.

    Access requires a *usable* lifecycle status AND the org switch (explicit
    override if present, else the product default). Visibility is presentational
    only and never gates access. ``maintenance`` / ``coming_soon`` / ``disabled``
    / ``internal`` are non-usable statuses ⇒ denied.
    """
    if not status_is_usable(status_value):
        return False
    if override_enabled is not None:
        return bool(override_enabled)
    return bool(default_enabled)


# --------------------------------------------------------------------------- #
# Per-org entitlement resolution                                               #
# --------------------------------------------------------------------------- #
async def _load_overrides(
    session: AsyncSession, organization_id: uuid.UUID
) -> dict[str, OrganizationEntitlement]:
    rows = (
        await session.scalars(
            select(OrganizationEntitlement).where(
                OrganizationEntitlement.organization_id == organization_id
            )
        )
    ).all()
    return {r.product_key: r for r in rows}


async def get_org_products(
    session: AsyncSession, organization_id: uuid.UUID
) -> list[dict[str, Any]]:
    """Detailed per-product entitlement view for one org (admin + self-service)."""
    products = await list_products(session)
    overrides = await _load_overrides(session, organization_id)
    out: list[dict[str, Any]] = []
    for p in products:
        ov = overrides.get(p.key)
        override_enabled = bool(ov.enabled) if ov is not None else None
        enabled = _effective_product_enabled(
            p.status, p.default_enabled, override_enabled
        )
        out.append(
            {
                **product_to_dict(p),
                "enabled": enabled,
                "has_override": ov is not None,
                "override_enabled": override_enabled,
                "maintenance": p.status == ProductStatus.MAINTENANCE,
                "coming_soon": p.status == ProductStatus.COMING_SOON,
                "beta": p.status == ProductStatus.BETA,
                "preview": p.status == ProductStatus.PREVIEW,
                "deprecated": p.status == ProductStatus.DEPRECATED,
            }
        )
    return out


async def set_org_entitlement(
    session: AsyncSession,
    organization_id: uuid.UUID,
    product_key: str,
    enabled: bool,
    *,
    admin_user_id: Optional[uuid.UUID] = None,
) -> dict[str, Any]:
    """Create or update an org's explicit override for a product.

    Returns ``{"before": {...}|None, "after": {...}}`` for audit diffing.
    """
    row = await session.scalar(
        select(OrganizationEntitlement).where(
            OrganizationEntitlement.organization_id == organization_id,
            OrganizationEntitlement.product_key == product_key,
        )
    )
    before = (
        {"product_key": row.product_key, "enabled": bool(row.enabled)}
        if row is not None
        else None
    )
    if row is None:
        row = OrganizationEntitlement(
            organization_id=organization_id,
            product_key=product_key,
            enabled=bool(enabled),
            updated_by_user_id=admin_user_id,
        )
        session.add(row)
    else:
        row.enabled = bool(enabled)
        row.updated_by_user_id = admin_user_id
    await session.commit()
    await session.refresh(row)
    invalidate_org(organization_id)
    after = {"product_key": row.product_key, "enabled": bool(row.enabled)}
    return {
        "organization_id": str(row.organization_id),
        "product_key": row.product_key,
        "enabled": bool(row.enabled),
        "before": before,
        "after": after,
    }


# --------------------------------------------------------------------------- #
# Analytics — cross-org adoption overview (platform admin)                     #
# --------------------------------------------------------------------------- #
async def entitlement_overview(session: AsyncSession) -> dict[str, Any]:
    """Per-product adoption counts across every organization.

    For each product, an org is *effectively enabled* when it has an explicit
    ``enabled`` override, or (having no override) the product's ``default_enabled``
    is set AND its status is usable. Non-usable statuses (maintenance / disabled /
    coming_soon / internal) count every org as disabled.
    """
    from app.database.models.organization import Organization

    products = await list_products(session)
    total_orgs = int(
        await session.scalar(
            select(func.count())
            .select_from(Organization)
            .where(Organization.deleted_at.is_(None))
        )
        or 0
    )

    # override counts per product_key
    override_rows = (
        await session.execute(
            select(
                OrganizationEntitlement.product_key,
                OrganizationEntitlement.enabled,
                func.count().label("n"),
            ).group_by(
                OrganizationEntitlement.product_key,
                OrganizationEntitlement.enabled,
            )
        )
    ).all()
    ov_enabled: dict[str, int] = {}
    ov_disabled: dict[str, int] = {}
    for product_key, enabled, n in override_rows:
        (ov_enabled if enabled else ov_disabled)[product_key] = int(n)

    items: list[dict[str, Any]] = []
    for p in products:
        oe = ov_enabled.get(p.key, 0)
        od = ov_disabled.get(p.key, 0)
        overrides_total = oe + od
        orgs_without_override = max(total_orgs - overrides_total, 0)
        default_on = status_is_usable(p.status) and bool(p.default_enabled)
        effective_enabled = oe + (orgs_without_override if default_on else 0)
        effective_enabled = min(effective_enabled, total_orgs)
        items.append(
            {
                "key": p.key,
                "name": p.display_name or p.name,
                "status": p.status,
                "version": p.version,
                "default_enabled": bool(p.default_enabled),
                "total_orgs": total_orgs,
                "enabled_orgs": effective_enabled,
                "disabled_orgs": max(total_orgs - effective_enabled, 0),
                "overrides": overrides_total,
                "overrides_enabled": oe,
                "overrides_disabled": od,
            }
        )
    return {"total_orgs": total_orgs, "products": items}
