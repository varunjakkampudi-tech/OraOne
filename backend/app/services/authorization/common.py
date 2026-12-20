"""Authorization pipeline: outcomes, decisions and enforcement switches."""

from __future__ import annotations

import logging
import os
from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Optional,
)
from fastapi import HTTPException


log = logging.getLogger("app.authorization")


def _flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, "true" if default else "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _enforce_flag(name: str) -> bool:
    """Explicit env wins; otherwise enforce everywhere except development."""
    raw = os.getenv(name)
    if raw is not None and raw.strip() != "":
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    from app.core.config import settings

    return settings.is_production


# Enforcement switches: fail-closed outside development (see module docstring).
ENFORCE_SUBSCRIPTION = _enforce_flag("AUTHZ_ENFORCE_SUBSCRIPTION")
ENFORCE_QUOTAS = _enforce_flag("AUTHZ_ENFORCE_QUOTAS")


class AuthzOutcome:
    ALLOW = "allow"
    DENY = "deny"
    MAINTENANCE = "maintenance"
    COMING_SOON = "coming_soon"
    TRIAL_EXPIRED = "trial_expired"
    SUBSCRIPTION_EXPIRED = "subscription_expired"
    USAGE_EXCEEDED = "usage_exceeded"
    QUOTA_UNAVAILABLE = "quota_unavailable"
    UNAUTHENTICATED = "unauthenticated"


#: Outcome → HTTP status for the dependency guards.
OUTCOME_STATUS: dict[str, int] = {
    AuthzOutcome.ALLOW: 200,
    AuthzOutcome.DENY: 403,
    AuthzOutcome.MAINTENANCE: 503,
    AuthzOutcome.COMING_SOON: 403,
    AuthzOutcome.TRIAL_EXPIRED: 402,
    AuthzOutcome.SUBSCRIPTION_EXPIRED: 402,
    AuthzOutcome.USAGE_EXCEEDED: 429,
    AuthzOutcome.QUOTA_UNAVAILABLE: 503,
    AuthzOutcome.UNAUTHENTICATED: 401,
}

_DENIED_OUTCOMES = frozenset(OUTCOME_STATUS) - {AuthzOutcome.ALLOW}


class PolicyResult:
    """The verdict a single policy returns."""

    ALLOW = "allow"  # this policy is satisfied; keep evaluating
    DENY = "deny"  # stop; the request is denied
    SKIP = "skip"  # not applicable (or evaluated-but-not-enforced)


@dataclass
class PolicyEval:
    """What one policy reports for the current context."""

    result: str  # PolicyResult.*
    outcome: str = AuthzOutcome.ALLOW  # meaningful when result == DENY
    reason: Optional[str] = None
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class AuthzDecision:
    """The result of one authorization evaluation."""

    allowed: bool
    outcome: str
    http_status: int
    reason: Optional[str] = None
    product: Optional[str] = None
    feature: Optional[str] = None
    permission: Optional[str] = None
    quota: Optional[str] = None
    meta: dict[str, Any] = field(default_factory=dict)
    trace: list[dict[str, Any]] = field(default_factory=list)

    def raise_for_denied(self) -> None:
        """Raise an ``HTTPException`` mirroring the decision if denied."""
        if not self.allowed:
            raise HTTPException(
                status_code=self.http_status,
                detail=self.reason or "You are not authorized to perform this action.",
            )


def _allow(**kw: Any) -> AuthzDecision:
    return AuthzDecision(True, AuthzOutcome.ALLOW, 200, **kw)


def _deny(outcome: str, reason: str, **kw: Any) -> AuthzDecision:
    return AuthzDecision(False, outcome, OUTCOME_STATUS[outcome], reason=reason, **kw)
