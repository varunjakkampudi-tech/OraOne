"""Authorization pipeline: subscription state and the authorization context."""

from __future__ import annotations

import uuid
from dataclasses import (
    dataclass,
    field,
)
from datetime import (
    datetime,
    timezone,
)
from typing import (
    Any,
    Optional,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.permissions import permissions_for
from app.database.models.billing import Subscription
from app.middleware.org_context import OrgContext
from app.services import entitlements as ent
from app.services import quotas

from app.services.authorization.common import (
    log,
    AuthzOutcome,
)


# --------------------------------------------------------------------------- #
# Subscription stage                                                          #
# --------------------------------------------------------------------------- #
async def _subscription_state(
    session: AsyncSession, organization_id: uuid.UUID
) -> dict[str, Any]:
    """Resolve an org's subscription posture (never raises).

    An org with no subscription row is **not** special-cased: it resolves to
    the default Free plan (``quotas._DEFAULT_PLAN``) and is evaluated like any
    other plan. Only explicitly terminal states (canceled / incomplete, or an
    expired trial) are marked ``blocked``.
    """
    try:
        sub = await session.scalar(
            select(Subscription).where(Subscription.organization_id == organization_id)
        )
    except Exception as e:  # pragma: no cover — resilience if table absent
        log.warning("subscription lookup failed for %s: %s", organization_id, e)
        return {
            "status": "unknown",
            "plan_code": quotas._DEFAULT_PLAN,
            "plan_limits": None,
            "blocked": False,
            "outcome": AuthzOutcome.ALLOW,
            "reason": None,
            "plan_source": "default_free",
        }

    if sub is None:
        # No subscription → resolve the default Free plan (consistent evaluation).
        return {
            "status": "none",
            "plan_code": quotas._DEFAULT_PLAN,
            "plan_limits": None,
            "blocked": False,
            "outcome": AuthzOutcome.ALLOW,
            "reason": None,
            "plan_source": "default_free",
        }

    status_value = getattr(sub.status, "value", str(sub.status))
    plan = getattr(sub, "plan", None)
    plan_code = getattr(getattr(plan, "code", None), "value", None) if plan else None
    plan_limits = getattr(plan, "limits", None) if plan else None
    now = datetime.now(timezone.utc)

    blocked, outcome, reason = False, AuthzOutcome.ALLOW, None
    if status_value in {"canceled", "incomplete"}:
        blocked, outcome = True, AuthzOutcome.SUBSCRIPTION_EXPIRED
        reason = "Your subscription is inactive. Please renew to continue."
    elif (
        status_value == "trialing"
        and sub.current_period_end
        and sub.current_period_end < now
    ):
        blocked, outcome = True, AuthzOutcome.TRIAL_EXPIRED
        reason = "Your free trial has ended. Upgrade to keep access."

    return {
        "status": status_value,
        "plan_code": plan_code or quotas._DEFAULT_PLAN,
        "plan_limits": plan_limits,
        "blocked": blocked,
        "outcome": outcome,
        "reason": reason,
        "plan_source": "subscription",
    }


# --------------------------------------------------------------------------- #
# Authorization context — one object every policy reads                        #
# --------------------------------------------------------------------------- #
@dataclass
class AuthorizationContext:
    """Everything a policy needs, resolved once and shared across the chain.

    The DB-backed pieces (subscription, entitlement snapshot) are resolved
    lazily and memoised so a chain never hits the DB twice for the same thing.
    """

    session: Optional[AsyncSession]
    org: Optional[OrgContext]
    product: Optional[str] = None
    feature: Optional[str] = None
    permission: Optional[str] = None
    quota: Optional[str] = None
    quota_amount: int = 1
    request: Any = None
    workspace_id: Optional[uuid.UUID] = None
    project_id: Optional[uuid.UUID] = None
    meta: dict[str, Any] = field(default_factory=dict)
    _subscription: Optional[dict[str, Any]] = field(default=None, repr=False)
    _snapshot: Optional[dict[str, Any]] = field(default=None, repr=False)

    # -- identity ----------------------------------------------------------- #
    @property
    def authenticated(self) -> bool:
        return (
            self.org is not None
            and getattr(self.org, "organization_id", None) is not None
        )

    @property
    def organization_id(self) -> Optional[uuid.UUID]:
        return getattr(self.org, "organization_id", None)

    @property
    def user_id(self) -> Optional[uuid.UUID]:
        return getattr(self.org, "user_id", None)

    @property
    def role(self) -> str:
        return getattr(self.org, "membership_role", "") or ""

    @property
    def roles(self) -> list[str]:
        return [self.role] if self.role else []

    @property
    def permissions(self) -> list[str]:
        return sorted(permissions_for(self.role)) if self.role else []

    # -- lazily-resolved state --------------------------------------------- #
    async def subscription(self) -> dict[str, Any]:
        if self._subscription is None:
            session, organization_id = self.session, self.organization_id
            if session is None or organization_id is None:
                # Fail closed: without a DB session/org the subscription
                # posture cannot be verified, so never fall through to the
                # default-Free allow path in _subscription_state.
                self._subscription = {
                    "status": "unknown",
                    "plan_code": quotas._DEFAULT_PLAN,
                    "plan_limits": None,
                    "blocked": True,
                    "outcome": AuthzOutcome.QUOTA_UNAVAILABLE,
                    "reason": "Authorization is temporarily unavailable. "
                    "Please try again shortly.",
                    "plan_source": "unavailable",
                }
            else:
                self._subscription = await _subscription_state(session, organization_id)
        return self._subscription

    async def snapshot(self) -> dict[str, Any]:
        if self._snapshot is None:
            session, organization_id = self.session, self.organization_id
            if session is None or organization_id is None:
                # Fail closed: an empty snapshot entitles no product/feature.
                self._snapshot = {}
            else:
                self._snapshot = await ent.get_cached_snapshot(session, organization_id)
        return self._snapshot

    @property
    def products(self) -> dict[str, bool]:
        return (self._snapshot or {}).get("products", {})

    @property
    def features(self) -> dict[str, bool]:
        return (self._snapshot or {}).get("features", {})


def build_context(
    session: Optional[AsyncSession],
    ctx: Optional[OrgContext],
    *,
    product: Optional[str] = None,
    feature: Optional[str] = None,
    permission: Optional[str] = None,
    quota: Optional[str] = None,
    quota_amount: int = 1,
    request: Any = None,
) -> AuthorizationContext:
    """Assemble the :class:`AuthorizationContext` for a request/intent."""
    return AuthorizationContext(
        session=session,
        org=ctx,
        product=product,
        feature=feature,
        permission=permission,
        quota=quota,
        quota_amount=quota_amount,
        request=request,
    )
