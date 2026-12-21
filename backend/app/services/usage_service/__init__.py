"""Usage metering & quota enforcement (Phase 12, Module 2).

Two kinds of metrics:

* **Resource** metrics (``users``, ``agents``, ``knowledge_bases``,
  ``workflows``, ``integrations``) — counted live from their own tables.
  A quota is the maximum number that may exist at once.

* **Metered** metrics (``ai_messages``, ``workflow_runs``, ``api_calls``,
  ``documents_processed``) — cumulative event counters stored in
  ``usage_counters`` and bucketed by period (daily or monthly). The quota
  is the maximum events allowed within the current window.

Plan limits live on ``Plan.limits`` (a JSON dict; ``-1`` means unlimited).
AI spend metrics carry fail-closed defaults when a plan omits them, so a
missing limit can never mean unbounded model spend. The active plan is
resolved via the org's subscription.

Implementation lives in this package's modules (common, metering, reservations, ai_reservations, counters);
this package re-exports every name the former single module defined
so existing imports keep working.
"""

from __future__ import annotations

from app.services.usage_service.common import (
    UNLIMITED,
    log,
    RESOURCE_METRICS,
    METERED_METRICS,
    _usd_cap_micro,
    _env_default_limit,
    _now,
    period_key,
    _limit_for,
    _metered_limit,
)
from app.services.usage_service.metering import (
    _plan_for,
    record_usage,
    _metered_value,
    _resource_count,
    _entry,
    usage_snapshot,
    check_quota,
    enforce_quota,
    enforce_seat_quota,
    seat_usage,
)
from app.services.usage_service.reservations import (
    reserve_metered,
    settle_metered,
    DEFAULT_DAILY_AI_TOKENS,
    reserve_ai_tokens,
    settle_ai_tokens,
)
from app.services.usage_service.ai_reservations import (
    AIReservation,
    estimate_prompt_tokens,
    estimate_cost_micro,
    reserve_ai_call,
    settle_ai_call,
    refund_ai_call,
    settle_from_response,
)
from app.services.usage_service.counters import (
    reserve_counter,
    record_counter,
    reserve_platform_ai_call,
)

__all__ = [
    "UNLIMITED",
    "log",
    "RESOURCE_METRICS",
    "METERED_METRICS",
    "_usd_cap_micro",
    "_env_default_limit",
    "_now",
    "period_key",
    "_limit_for",
    "_plan_for",
    "record_usage",
    "_metered_value",
    "_resource_count",
    "_entry",
    "usage_snapshot",
    "check_quota",
    "enforce_quota",
    "enforce_seat_quota",
    "seat_usage",
    "_metered_limit",
    "reserve_metered",
    "settle_metered",
    "DEFAULT_DAILY_AI_TOKENS",
    "reserve_ai_tokens",
    "settle_ai_tokens",
    "AIReservation",
    "estimate_prompt_tokens",
    "estimate_cost_micro",
    "reserve_ai_call",
    "settle_ai_call",
    "refund_ai_call",
    "settle_from_response",
    "reserve_counter",
    "record_counter",
    "reserve_platform_ai_call",
]
