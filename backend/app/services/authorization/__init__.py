"""AuthorizationService — the single authorization pipeline for OraOne.

Every authorization question in the platform flows through one function,
:func:`authorize`, which evaluates an ordered chain of **policies**:

    Authentication → Subscription → Maintenance → Entitlement
        → Feature Flag → Permission (RBAC) → Quota

Each policy inspects one shared :class:`AuthorizationContext` and returns
``allow`` / ``deny`` / ``skip``. The engine stops at the first ``deny`` and
records a :class:`DecisionTrace` of every step, so a denied request explains
*exactly* which policy blocked it (invaluable in production).

Callers never hand-roll ``if feature_enabled`` checks. Routes attach a dependency
(:func:`require_product` / :func:`require_feature` / :func:`require_permission`
/ :func:`require_authorization`); WebSockets and background jobs call
:func:`authorize` directly and inspect the returned :class:`AuthzDecision` (no
HTTP exception is raised for them).

The decision carries a rich *outcome* — not just allow/deny:

    allow · deny · maintenance · coming_soon · trial_expired
    · subscription_expired · usage_exceeded · unauthenticated

Enforcement policy:
    * Authentication / entitlement / maintenance / feature / RBAC are
      **enforced** (they already were).
    * Subscription and quota policies **deny by default outside
      development** (fail-closed: a production env that forgets the flags
      still enforces). ``AUTHZ_ENFORCE_SUBSCRIPTION`` /
      ``AUTHZ_ENFORCE_QUOTAS`` explicitly set to false is the deliberate
      opt-out for a monitored rollout; in development they default off.

Plan resolution: an org with no subscription row is **not** special-cased — it
resolves to the default Free plan and is evaluated like every other plan, so
authorization and (later) billing stay consistent.

Implementation lives in this package's modules (common, context, policies, engine);
this package re-exports every name the former single module defined
so existing imports keep working.
"""

from __future__ import annotations

import logging
import os
import time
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
from fastapi import (
    Depends,
    HTTPException,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.permissions import (
    has_permission,
    permissions_for,
)
from app.database.models.billing import Subscription
from app.database.models.product import ProductStatus
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)
from app.services import entitlements as ent
from app.services import metrics
from app.services import quotas

from app.services.authorization.common import (
    log,
    _flag,
    _enforce_flag,
    ENFORCE_SUBSCRIPTION,
    ENFORCE_QUOTAS,
    AuthzOutcome,
    OUTCOME_STATUS,
    _DENIED_OUTCOMES,
    PolicyResult,
    PolicyEval,
    AuthzDecision,
    _allow,
    _deny,
)
from app.services.authorization.context import (
    _subscription_state,
    AuthorizationContext,
    build_context,
)
from app.services.authorization.policies import (
    Policy,
    AuthenticationPolicy,
    SubscriptionPolicy,
    MaintenancePolicy,
    EntitlementPolicy,
    FeaturePolicy,
    PermissionPolicy,
    QuotaPolicy,
    DEFAULT_POLICIES,
)
from app.services.authorization.engine import (
    _run_policies,
    authorize,
    require_product,
    require_feature,
    require_permission,
    require_authorization,
)

__all__ = [
    "log",
    "_flag",
    "_enforce_flag",
    "ENFORCE_SUBSCRIPTION",
    "ENFORCE_QUOTAS",
    "AuthzOutcome",
    "OUTCOME_STATUS",
    "_DENIED_OUTCOMES",
    "PolicyResult",
    "PolicyEval",
    "AuthzDecision",
    "_allow",
    "_deny",
    "_subscription_state",
    "AuthorizationContext",
    "Policy",
    "AuthenticationPolicy",
    "SubscriptionPolicy",
    "MaintenancePolicy",
    "EntitlementPolicy",
    "FeaturePolicy",
    "PermissionPolicy",
    "QuotaPolicy",
    "DEFAULT_POLICIES",
    "_run_policies",
    "build_context",
    "authorize",
    "require_product",
    "require_feature",
    "require_permission",
    "require_authorization",
    "logging",
    "os",
    "time",
    "uuid",
    "dataclass",
    "field",
    "datetime",
    "timezone",
    "Any",
    "Optional",
    "Depends",
    "HTTPException",
    "select",
    "AsyncSession",
    "has_permission",
    "permissions_for",
    "Subscription",
    "ProductStatus",
    "get_db",
    "OrgContext",
    "get_current_organization",
    "ent",
    "metrics",
    "quotas",
]
