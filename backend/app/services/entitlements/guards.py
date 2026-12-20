"""Entitlement engine: FastAPI dependency guards."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)


def require_product(product_key: str):
    """Dependency factory: block a route unless the caller's org may use
    ``product_key`` (fail-closed).

    Thin wrapper that routes through the unified :mod:`app.services.authorization`
    pipeline, so product, feature, subscription, RBAC and quota checks all share
    one code path. ``503`` for maintenance, ``403`` for coming-soon / disabled /
    not-entitled.

    Attach to *authenticated* routers only — it resolves the org from
    :func:`get_current_organization`, so it must never guard unauthenticated
    webhooks (e.g. Twilio callbacks / media streams).
    """

    async def _checker(
        ctx: OrgContext = Depends(get_current_organization),
        session: AsyncSession = Depends(get_db),
    ) -> OrgContext:
        # Lazy import avoids a circular import (authorization imports this module).
        from app.services import authorization as authz

        decision = await authz.authorize(session, ctx, product=product_key)
        decision.raise_for_denied()
        return ctx

    return _checker


def require_feature(feature_name: str):
    """Dependency factory: block a route unless ``feature_name`` (and its parent
    product) is enabled for the caller's org (fail-closed).

    Routes through the unified authorization pipeline (see :func:`require_product`).
    """

    async def _checker(
        ctx: OrgContext = Depends(get_current_organization),
        session: AsyncSession = Depends(get_db),
    ) -> OrgContext:
        from app.services import authorization as authz

        decision = await authz.authorize(session, ctx, feature=feature_name)
        decision.raise_for_denied()
        return ctx

    return _checker
