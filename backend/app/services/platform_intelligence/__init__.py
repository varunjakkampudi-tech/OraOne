"""Platform-intelligence service for the Super Admin Control Center.

Derived, cross-tenant platform features (cost, quality, benchmarking,
health, fraud, compliance, tenant isolation) computed from real data.
The implementation lives in this package's modules (common, cost,
quality, operations, compliance); this package re-exports every name
the former single module exposed so existing imports keep working.
"""

from __future__ import annotations

from app.services.platform_intelligence.common import (
    CHEAPER_MODEL,
    DEFAULT_MODEL_PRICE_PER_MTOK,
    EMBEDDING_PER_MTOK,
    KNOWLEDGE_SEARCH_PRICE,
    MODEL_PRICE_PER_MTOK,
    _count,
    _now,
    _price_for_model,
    _round,
    _scalar,
    log,
)
from app.services.platform_intelligence.compliance import (
    _framework_readiness,
    compliance,
    tenant_isolation,
)
from app.services.platform_intelligence.cost import (
    _cost_recommendations,
    _estimate_mrr,
    _share,
    cost_optimization,
)
from app.services.platform_intelligence.operations import (
    benchmarking,
    fraud_detection,
    health_monitor,
)
from app.services.platform_intelligence.quality import (
    _score_conversation,
    quality_monitoring,
    self_improvement,
)

__all__ = [
    "CHEAPER_MODEL",
    "DEFAULT_MODEL_PRICE_PER_MTOK",
    "EMBEDDING_PER_MTOK",
    "KNOWLEDGE_SEARCH_PRICE",
    "MODEL_PRICE_PER_MTOK",
    "_count",
    "_cost_recommendations",
    "_estimate_mrr",
    "_framework_readiness",
    "_now",
    "_price_for_model",
    "_round",
    "_scalar",
    "_score_conversation",
    "_share",
    "benchmarking",
    "compliance",
    "cost_optimization",
    "fraud_detection",
    "health_monitor",
    "log",
    "quality_monitoring",
    "self_improvement",
    "tenant_isolation",
]
