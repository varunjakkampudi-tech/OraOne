"""Authorization pipeline: the individual policies and their default order."""

from __future__ import annotations

from app.core.permissions import has_permission
from app.database.models.product import ProductStatus
from app.services import metrics
from app.services import quotas

from app.services.authorization.common import (
    ENFORCE_SUBSCRIPTION,
    ENFORCE_QUOTAS,
    AuthzOutcome,
    PolicyResult,
    PolicyEval,
)
from app.services.authorization.context import AuthorizationContext


# --------------------------------------------------------------------------- #
# Policies                                                                     #
# --------------------------------------------------------------------------- #
class Policy:
    """A single, composable authorization rule."""

    name = "policy"

    async def evaluate(
        self, actx: AuthorizationContext
    ) -> PolicyEval:  # pragma: no cover
        raise NotImplementedError


class AuthenticationPolicy(Policy):
    name = "authentication"

    async def evaluate(self, actx: AuthorizationContext) -> PolicyEval:
        if not actx.authenticated:
            return PolicyEval(
                PolicyResult.DENY,
                AuthzOutcome.UNAUTHENTICATED,
                "Authentication required.",
            )
        return PolicyEval(PolicyResult.ALLOW)


class SubscriptionPolicy(Policy):
    """Blocks on inactive subscription / expired trial. Handles both the
    ``subscription_expired`` and ``trial_expired`` outcomes."""

    name = "subscription"

    async def evaluate(self, actx: AuthorizationContext) -> PolicyEval:
        sub = await actx.subscription()
        actx.meta["subscription"] = sub["status"]
        actx.meta["plan"] = sub.get("plan_code")
        if not sub["blocked"]:
            return PolicyEval(
                PolicyResult.ALLOW,
                detail={"status": sub["status"], "plan": sub.get("plan_code")},
            )
        metrics.inc("authorization_subscription_blocked_total", outcome=sub["outcome"])
        if ENFORCE_SUBSCRIPTION:
            return PolicyEval(PolicyResult.DENY, sub["outcome"], sub["reason"])
        # Evaluated but enforcement is off — record and continue.
        return PolicyEval(
            PolicyResult.SKIP,
            sub["outcome"],
            sub["reason"],
            detail={"would_deny": True, "enforced": False},
        )


class MaintenancePolicy(Policy):
    name = "maintenance"

    async def evaluate(self, actx: AuthorizationContext) -> PolicyEval:
        if not actx.product:
            return PolicyEval(PolicyResult.SKIP)
        snap = await actx.snapshot()
        if snap.get("maintenance", {}).get(actx.product, False):
            metrics.inc("maintenance_denied_total", product=actx.product)
            return PolicyEval(
                PolicyResult.DENY,
                AuthzOutcome.MAINTENANCE,
                f"The '{actx.product}' product is temporarily under maintenance.",
            )
        return PolicyEval(PolicyResult.ALLOW)


class EntitlementPolicy(Policy):
    name = "entitlement"

    async def evaluate(self, actx: AuthorizationContext) -> PolicyEval:
        if not actx.product:
            return PolicyEval(PolicyResult.SKIP)
        snap = await actx.snapshot()
        if snap.get("products", {}).get(actx.product, False):
            return PolicyEval(PolicyResult.ALLOW)
        status_value = snap.get("statuses", {}).get(actx.product)
        if status_value == ProductStatus.COMING_SOON:
            return PolicyEval(
                PolicyResult.DENY,
                AuthzOutcome.COMING_SOON,
                f"The '{actx.product}' product is coming soon and isn't available yet.",
            )
        return PolicyEval(
            PolicyResult.DENY,
            AuthzOutcome.DENY,
            f"Your workspace does not have access to the '{actx.product}' "
            "product. Contact your administrator.",
        )


class FeaturePolicy(Policy):
    name = "feature_flag"

    async def evaluate(self, actx: AuthorizationContext) -> PolicyEval:
        if not actx.feature:
            return PolicyEval(PolicyResult.SKIP)
        snap = await actx.snapshot()
        metrics.inc("feature_flag_evaluations_total", feature=actx.feature)
        if snap.get("features", {}).get(actx.feature, False):
            return PolicyEval(PolicyResult.ALLOW)
        return PolicyEval(
            PolicyResult.DENY,
            AuthzOutcome.DENY,
            f"The '{actx.feature}' feature is not enabled for your workspace.",
        )


class PermissionPolicy(Policy):
    name = "permission"

    async def evaluate(self, actx: AuthorizationContext) -> PolicyEval:
        if not actx.permission:
            return PolicyEval(PolicyResult.SKIP)
        if has_permission(actx.role, actx.permission):
            return PolicyEval(PolicyResult.ALLOW)
        return PolicyEval(
            PolicyResult.DENY,
            AuthzOutcome.DENY,
            f"Your role does not permit '{actx.permission}'.",
        )


class QuotaPolicy(Policy):
    name = "quota"

    async def evaluate(self, actx: AuthorizationContext) -> PolicyEval:
        if not actx.quota:
            return PolicyEval(PolicyResult.SKIP)
        session, organization_id = actx.session, actx.organization_id
        if session is None or organization_id is None:
            # Fail closed, like the unmeasured-quota path below: a limit
            # that cannot be verified is never silently allowed.
            return PolicyEval(
                PolicyResult.DENY,
                AuthzOutcome.QUOTA_UNAVAILABLE,
                "Usage limits cannot be verified right now. Please try again shortly.",
            )
        sub = await actx.subscription()
        qd = await quotas.check_quota(
            session,
            organization_id,
            actx.quota,
            amount=actx.quota_amount,
            plan_code=sub["plan_code"],
            plan_limits=sub["plan_limits"],
        )
        actx.meta["quota"] = {
            "key": qd.key,
            "limit": qd.limit,
            "used": qd.used,
            "remaining": qd.remaining,
            "outcome": qd.outcome,
        }
        if qd.allowed:
            return PolicyEval(PolicyResult.ALLOW, detail=actx.meta["quota"])
        if qd.outcome == "unmeasured":
            # Fail closed in production: an unmeasured limit is never silently
            # allowed, regardless of the enforcement switch.
            return PolicyEval(
                PolicyResult.DENY,
                AuthzOutcome.QUOTA_UNAVAILABLE,
                qd.meta.get("reason", quotas.UNMEASURED_REASON),
            )
        metrics.inc("quota_exceeded_total", quota=actx.quota)
        if ENFORCE_QUOTAS:
            return PolicyEval(
                PolicyResult.DENY,
                AuthzOutcome.USAGE_EXCEEDED,
                f"You have reached your '{actx.quota}' limit for this billing period.",
            )
        return PolicyEval(
            PolicyResult.SKIP,
            AuthzOutcome.USAGE_EXCEEDED,
            detail={"would_deny": True, "enforced": False, **actx.meta["quota"]},
        )


#: The ordered policy chain. Prepend/append to extend authorization without
#: touching :func:`authorize` — adding a future rule is a one-line change.
DEFAULT_POLICIES: tuple[Policy, ...] = (
    AuthenticationPolicy(),
    SubscriptionPolicy(),
    MaintenancePolicy(),
    EntitlementPolicy(),
    FeaturePolicy(),
    PermissionPolicy(),
    QuotaPolicy(),
)
