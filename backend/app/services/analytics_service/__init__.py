"""Organization analytics aggregation (Phase 12, Module 6).

Read-only, org-scoped roll-ups across the Postgres system-of-record:
totals, daily time-series and categorical breakdowns. Everything is
computed live (no materialised table) and scoped strictly by
``organization_id``.

The implementation lives in this package's modules (common, overview,
product, operations, insights); this package re-exports every name the
former single module exposed so existing imports keep working.
"""

from __future__ import annotations

from app.services.analytics_service.common import (
    DEFAULT_DAYS,
    _count,
    _fill_series,
    _grouped,
    HUMAN_COST_PER_CONVERSATION,
    MAX_DAYS,
    MODEL_PRICING,
)
from app.services.analytics_service.overview import (
    org_overview,
)
from app.services.analytics_service.product import (
    chat_analytics,
    agent_analytics,
    knowledge_analytics,
    rag_analytics,
    widget_analytics,
)
from app.services.analytics_service.operations import (
    workflow_analytics,
    integration_analytics,
    cost_analytics,
)
from app.services.analytics_service.daily_report import daily_report
from app.services.analytics_service.insights import (
    MODULE_FUNCTIONS,
    insights_analytics,
    user_team_analytics,
    executive_summary,
)

__all__ = [
    "DEFAULT_DAYS",
    "HUMAN_COST_PER_CONVERSATION",
    "MAX_DAYS",
    "MODEL_PRICING",
    "MODULE_FUNCTIONS",
    "_count",
    "_fill_series",
    "_grouped",
    "org_overview",
    "daily_report",
    "chat_analytics",
    "agent_analytics",
    "knowledge_analytics",
    "rag_analytics",
    "widget_analytics",
    "workflow_analytics",
    "integration_analytics",
    "cost_analytics",
    "insights_analytics",
    "user_team_analytics",
    "executive_summary",
]
