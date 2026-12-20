"""Workspace-intelligence service (org-scoped chat platform dashboard).

Higher-order, AI-flavoured features computed from a single tenant's **own**
data (RLS-scoped). Each function takes the request's organization id and
degrades to a safe result rather than raising.

* AI Optimization Score   — :func:`optimization_score`   (#17)
* Knowledge Coverage      — :func:`knowledge_coverage`   (#11)
* Revenue Attribution     — :func:`revenue_attribution`  (#13)
* Customer 360 + Journey  — :func:`customer_360`         (#14 / #12)
* AI Confidence Heatmap   — :func:`confidence_heatmap`   (#10)
* Conversation Simulator  — :func:`simulate`             (#9)

Costs/scores are transparent heuristics, never a billing source of truth.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession


log = logging.getLogger("app.workspace_intelligence")

# Lead pipeline value assumptions (USD) — transparent, overridable later.
AVG_DEAL_VALUE = 1200.0
FRESHNESS_STALE_DAYS = 120


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def _round(x: float, n: int = 2) -> float:
    try:
        return round(float(x), n)
    except Exception:
        return 0.0


async def _count(session: AsyncSession, stmt) -> int:
    try:
        return int(await session.scalar(stmt) or 0)
    except Exception as e:  # pragma: no cover
        log.warning("wi count failed: %s", e)
        return 0


async def _scalar(session: AsyncSession, stmt, default: float = 0.0) -> float:
    try:
        return float(await session.scalar(stmt) or default)
    except Exception as e:  # pragma: no cover
        log.warning("wi scalar failed: %s", e)
        return default
