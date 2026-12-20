"""Usage service: metric registry, period keys and limit resolution."""

from __future__ import annotations

import logging
import math
import os
from datetime import (
    datetime,
    timezone,
)
from typing import Optional
from app.database.models.agent import Agent
from app.database.models.integration import Integration
from app.database.models.knowledge_base import KnowledgeBase
from app.database.models.project import Project
from app.database.models.organization_member import OrganizationMember
from app.database.models.workflow import Workflow


UNLIMITED = -1

log = logging.getLogger("app.usage")

# ── metric registry ─────────────────────────────────────────────────────
# Resource metrics: live counts. ``limit_key`` maps onto Plan.limits.
RESOURCE_METRICS: dict[str, dict] = {
    "users": {
        "label": "Team Members",
        "limit_key": "users",
        "model": OrganizationMember,
    },
    "agents": {"label": "Agents", "limit_key": "agents", "model": Agent},
    "knowledge_bases": {
        "label": "Knowledge Bases",
        "limit_key": "knowledge_bases",
        "model": KnowledgeBase,
    },
    "workflows": {"label": "Workflows", "limit_key": "workflows", "model": Workflow},
    "integrations": {
        "label": "Integrations",
        "limit_key": "integrations",
        "model": Integration,
    },
    # Workspaces. The free plan advertises one; plans without an explicit
    # limit stay unlimited (see _limit_for).
    "projects": {"label": "Workspaces", "limit_key": "projects", "model": Project},
}

# Metered metrics: accumulating counters. ``granularity`` decides the bucket.
METERED_METRICS: dict[str, dict] = {
    "ai_messages": {
        "label": "AI Messages / day",
        "limit_key": "ai_messages_per_day",
        "granularity": "day",
        # Fail closed: a plan that omits the limit gets the free-tier cap,
        # never unlimited AI messages. Operators may tune the default with
        # AI_DAILY_MESSAGE_CAP; a plan's explicit limit still wins.
        "default_limit": 100,
        "default_env": "AI_DAILY_MESSAGE_CAP",
    },
    "ai_tokens": {
        "label": "AI Tokens / month",
        "limit_key": "ai_tokens_per_month",
        "granularity": "month",
        # Fail closed like ai_messages: a plan that omits the limit gets the
        # free-tier allowance, never unbounded model spend. Paid plans that
        # intend no token cap set ai_tokens_per_month=-1 explicitly.
        # Operators may tune the default with AI_MONTHLY_TOKEN_CAP.
        "default_limit": 250000,
        "default_env": "AI_MONTHLY_TOKEN_CAP",
    },
    "workflow_runs": {
        "label": "Workflow Runs / mo",
        "limit_key": None,
        "granularity": "month",
    },
    "api_calls": {"label": "API Calls / mo", "limit_key": None, "granularity": "month"},
    "documents_processed": {
        "label": "Documents Processed / mo",
        "limit_key": None,
        "granularity": "month",
    },
}


def _usd_cap_micro(env_key: str, default_usd: float) -> int:
    """Parse a USD cap env var into micro-USD.

    Invalid or negative values use the default: a mistyped cap must never
    silently become "unlimited" (or, for a negative, a confusing zero that
    looks like an outage). An explicit 0 is honoured and blocks all spend.
    """
    raw = os.environ.get(env_key, "").strip()
    try:
        usd = float(raw) if raw else default_usd
    except ValueError:
        usd = default_usd
    if usd < 0 or not math.isfinite(usd):
        usd = default_usd
    return max(0, int(round(usd * 1_000_000)))


def _env_default_limit(spec: dict) -> int:
    """A metric's default limit, tuned by its env var when one is set.

    Read live (not at import) so console-saved overrides apply on restart
    exactly like other settings, and tests can pin values. Invalid or
    negative values fall back to the code default — never to unlimited.
    An explicit 0 is honoured and blocks the metric entirely.
    """
    env_key = spec.get("default_env")
    default = int(spec.get("default_limit", UNLIMITED))
    if not env_key:
        return default
    raw = os.environ.get(env_key, "").strip()
    if not raw:
        return default
    if spec.get("default_env_usd"):
        return _usd_cap_micro(env_key, default / 1_000_000)
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


# Dollar caps (denial-of-wallet). Estimated spend is reserved before a call
# from catalogue pricing and settled to the actual estimate afterwards.
# Operators tune via AI_DAILY_USD_CAP / AI_MONTHLY_USD_CAP (USD, per org);
# a plan may override with ai_cost_micro_usd_per_day / _per_month limits
# (-1 removes the cap for that plan).
METERED_METRICS["ai_cost_micro_usd_daily"] = {
    "label": "AI cost per day",
    "limit_key": "ai_cost_micro_usd_per_day",
    "granularity": "day",
    # Code default $1/day; AI_DAILY_USD_CAP tunes it (read live).
    "default_limit": 1_000_000,
    "default_env": "AI_DAILY_USD_CAP",
    "default_env_usd": True,
}

METERED_METRICS["ai_cost_micro_usd"] = {
    "label": "AI cost per month",
    "limit_key": "ai_cost_micro_usd_per_month",
    "granularity": "month",
    # Code default $5/month; AI_MONTHLY_USD_CAP tunes it (read live).
    "default_limit": 5_000_000,
    "default_env": "AI_MONTHLY_USD_CAP",
    "default_env_usd": True,
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def period_key(granularity: str, *, at: Optional[datetime] = None) -> str:
    """Return the bucket key for a metered metric."""
    moment = at or _now()
    if granularity == "month":
        return moment.strftime("%Y-%m")
    return moment.strftime("%Y-%m-%d")  # default: daily


def _limit_for(limits: dict, key: Optional[str]) -> int:
    """Resolve a plan limit. Missing key or -1 => unlimited."""
    if not key:
        return UNLIMITED
    val = limits.get(key, UNLIMITED)
    try:
        return int(val)
    except (TypeError, ValueError):
        return UNLIMITED


def _metered_limit(limits: dict, spec: dict) -> int:
    """A plan's explicit limit, else the metric's default, else unlimited.

    A default is never allowed to exceed the plan's monthly AI token allowance:
    a daily cap larger than the monthly allowance could never be the limit that
    applies first, so it would do nothing.
    """
    if spec["limit_key"] in limits:
        return _limit_for(limits, spec["limit_key"])
    default = _env_default_limit(spec)
    if spec.get("cap_default_at_monthly") and default != UNLIMITED:
        monthly = _limit_for(limits, METERED_METRICS["ai_tokens"]["limit_key"])
        if monthly != UNLIMITED:
            return min(default, monthly)
    return default
