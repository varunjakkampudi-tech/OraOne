"""Authorization pipeline: policy engine, authorize() and dependency guards."""

from __future__ import annotations

import time
from typing import (
    Any,
    Optional,
)
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)
from app.services import metrics

from app.services.authorization.common import (
    PolicyResult,
    AuthzDecision,
    _allow,
    _deny,
)
from app.services.authorization.context import (
    AuthorizationContext,
    build_context,
)
from app.services.authorization.policies import (
    Policy,
    DEFAULT_POLICIES,
)


# --------------------------------------------------------------------------- #
# Policy engine                                                               #
# --------------------------------------------------------------------------- #
async def _run_policies(
    actx: AuthorizationContext,
    policies: tuple[Policy, ...] = DEFAULT_POLICIES,
) -> AuthzDecision:
    """Evaluate the chain, stopping at the first deny. Builds a full trace."""
    trace: list[dict[str, Any]] = []
    for policy in policies:
        ev = await policy.evaluate(actx)
        entry: dict[str, Any] = {"policy": policy.name, "result": ev.result}
        if ev.result == PolicyResult.DENY:
            entry["outcome"] = ev.outcome
        if ev.reason:
            entry["reason"] = ev.reason
        if ev.detail:
            entry["detail"] = ev.detail
        trace.append(entry)
        if ev.result == PolicyResult.DENY:
            return _deny(
                ev.outcome,
                ev.reason or "Denied.",
                product=actx.product,
                feature=actx.feature,
                permission=actx.permission,
                quota=actx.quota,
                meta=actx.meta,
                trace=trace,
            )
    return _allow(
        product=actx.product,
        feature=actx.feature,
        permission=actx.permission,
        quota=actx.quota,
        meta=actx.meta,
        trace=trace,
    )


async def authorize(
    session: Optional[AsyncSession],
    ctx: Optional[OrgContext],
    *,
    product: Optional[str] = None,
    feature: Optional[str] = None,
    permission: Optional[str] = None,
    quota: Optional[str] = None,
    quota_amount: int = 1,
    request: Any = None,
    policies: tuple[Policy, ...] = DEFAULT_POLICIES,
) -> AuthzDecision:
    """Run the full authorization pipeline and return a :class:`AuthzDecision`.

    Safe for HTTP routes, WebSockets and background jobs alike — it never raises
    for a denial (use :meth:`AuthzDecision.raise_for_denied` when you want HTTP
    semantics). The returned decision carries a ``trace`` of every policy that
    ran. Records latency + outcome metrics for every call.
    """
    actx = build_context(
        session,
        ctx,
        product=product,
        feature=feature,
        permission=permission,
        quota=quota,
        quota_amount=quota_amount,
        request=request,
    )
    start = time.perf_counter()
    decision: Optional[AuthzDecision] = None
    try:
        decision = await _run_policies(actx, policies)
        return decision
    finally:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        metrics.observe("authorization_latency_ms", elapsed_ms)
        outcome = decision.outcome if decision else "error"
        metrics.inc("authorization_total", outcome=outcome)
        if decision is None or not decision.allowed:
            metrics.inc("authorization_denied_total", outcome=outcome)


# --------------------------------------------------------------------------- #
# FastAPI dependency guards (all route through :func:`authorize`)             #
# --------------------------------------------------------------------------- #
def require_product(product_key: str):
    """Block a route unless the caller's org may use ``product_key``."""

    async def _checker(
        ctx: OrgContext = Depends(get_current_organization),
        session: AsyncSession = Depends(get_db),
    ) -> OrgContext:
        decision = await authorize(session, ctx, product=product_key)
        decision.raise_for_denied()
        return ctx

    return _checker


def require_feature(feature_name: str):
    """Block a route unless ``feature_name`` (and its parent product) is on."""

    async def _checker(
        ctx: OrgContext = Depends(get_current_organization),
        session: AsyncSession = Depends(get_db),
    ) -> OrgContext:
        decision = await authorize(session, ctx, feature=feature_name)
        decision.raise_for_denied()
        return ctx

    return _checker


def require_permission(permission: str):
    """Block a route unless the caller's role grants ``permission``."""

    async def _checker(
        ctx: OrgContext = Depends(get_current_organization),
        session: AsyncSession = Depends(get_db),
    ) -> OrgContext:
        decision = await authorize(session, ctx, permission=permission)
        decision.raise_for_denied()
        return ctx

    return _checker


def require_authorization(
    *,
    product: Optional[str] = None,
    feature: Optional[str] = None,
    permission: Optional[str] = None,
    quota: Optional[str] = None,
):
    """Compose several checks into one dependency (all must pass)."""

    async def _checker(
        ctx: OrgContext = Depends(get_current_organization),
        session: AsyncSession = Depends(get_db),
    ) -> OrgContext:
        decision = await authorize(
            session,
            ctx,
            product=product,
            feature=feature,
            permission=permission,
            quota=quota,
        )
        decision.raise_for_denied()
        return ctx

    return _checker
