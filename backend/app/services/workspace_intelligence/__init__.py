"""Workspace-intelligence service (org-scoped chat platform dashboard).

Higher-order, AI-flavoured features computed from a single tenant's own
data (RLS-scoped). Each function takes the request's organization id and
degrades to a safe result rather than raising.

The implementation lives in this package's modules (common, scores,
revenue, customers, simulation); this package re-exports every name the
former single module exposed so existing imports keep working.

Costs/scores are transparent heuristics, never a billing source of truth.
"""

from __future__ import annotations

from app.services.workspace_intelligence.common import (
    AVG_DEAL_VALUE,
    FRESHNESS_STALE_DAYS,
    _clamp,
    _count,
    _iso,
    _now,
    _round,
    _scalar,
    log,
)
from app.services.workspace_intelligence.customers import (
    confidence_heatmap,
    customer_360,
)
from app.services.workspace_intelligence.revenue import revenue_attribution
from app.services.workspace_intelligence.scores import (
    knowledge_coverage,
    optimization_score,
)
from app.services.workspace_intelligence.simulation import (
    SIM_SCENARIOS,
    _agent_prompt,
    _extract_json,
    _simulate_one,
    _simulate_recs,
    simulate,
)

__all__ = [
    "AVG_DEAL_VALUE",
    "SIM_SCENARIOS",
    "_agent_prompt",
    "_clamp",
    "_count",
    "_extract_json",
    "_iso",
    "_now",
    "_round",
    "_scalar",
    "_simulate_one",
    "_simulate_recs",
    "FRESHNESS_STALE_DAYS",
    "confidence_heatmap",
    "customer_360",
    "knowledge_coverage",
    "log",
    "optimization_score",
    "revenue_attribution",
    "simulate",
]
