"""Platform-intelligence service for the Super Admin Control Center.

This module powers the higher-order, AI-flavoured platform features that are
derived from **real data across all tenants**:

* Cost Optimization Engine  — :func:`cost_optimization`
* AI Quality Monitoring     — :func:`quality_monitoring`
* AI Self-Improvement       — :func:`self_improvement`
* AI Benchmarking           — :func:`benchmarking`
* AI Health Monitor         — :func:`health_monitor`
* AI Fraud Detection        — :func:`fraud_detection`
* Compliance posture        — :func:`compliance`
* Tenant-isolation posture  — :func:`tenant_isolation`

Every function reads cross-tenant (only reachable through
:func:`app.api.super_admin.deps.get_platform_admin`) and degrades to a safe,
zero/empty result rather than raising. Costs are *estimates* computed from a
transparent published price book (:data:`PRICE_BOOK`); nothing here pretends to
be a billing source of truth.

Shared helpers and the price book live here; the engines live in the
sibling modules (cost, quality, operations, compliance) and are
re-exported by the package ``__init__``.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession


log = logging.getLogger("app.super_admin.intelligence")


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _count(session: AsyncSession, stmt) -> int:
    try:
        return int(await session.scalar(stmt) or 0)
    except Exception as e:  # pragma: no cover
        log.warning("intelligence count failed: %s", e)
        return 0


async def _scalar(session: AsyncSession, stmt, default: float = 0.0) -> float:
    try:
        return float(await session.scalar(stmt) or default)
    except Exception as e:  # pragma: no cover
        log.warning("intelligence scalar failed: %s", e)
        return default


def _round(x: float, n: int = 2) -> float:
    try:
        return round(float(x), n)
    except Exception:
        return 0.0


# --------------------------------------------------------------------------- #
# Price book — transparent, editable cost assumptions (USD).                  #
# These are list prices for popular providers; the engine multiplies them by  #
# real measured volume (tokens) to estimate spend.                            #
# --------------------------------------------------------------------------- #
# USD per 1,000,000 tokens (blended prompt+completion).
MODEL_PRICE_PER_MTOK: dict[str, float] = {
    "openai/gpt-5.5": 5.00,
    "anthropic/claude-sonnet-4": 6.00,
    "google/gemini-2.5-pro": 3.50,
    "google/gemini-2.5-flash": 0.30,
    "x-ai/grok-2": 5.00,
    "mistral/mistral-large": 4.00,
    "deepseek/deepseek-chat": 0.28,
    "openai.gpt-oss-120b-1:0": 0.60,
    "openai.gpt-oss-20b-1:0": 0.20,
}
DEFAULT_MODEL_PRICE_PER_MTOK = 3.00

# USD per knowledge (vector) search and per embedding generation.
KNOWLEDGE_SEARCH_PRICE = 0.00002
EMBEDDING_PER_MTOK = 0.02

# Cheaper-model substitution suggestions (model -> (cheaper, est_saving_pct)).
CHEAPER_MODEL = {
    "openai/gpt-5.5": ("google/gemini-2.5-flash", 90),
    "anthropic/claude-sonnet-4": ("google/gemini-2.5-flash", 92),
    "google/gemini-2.5-pro": ("google/gemini-2.5-flash", 88),
    "x-ai/grok-2": ("deepseek/deepseek-chat", 94),
    "mistral/mistral-large": ("deepseek/deepseek-chat", 92),
}


def _price_for_model(model: Optional[str]) -> float:
    if not model or not model.strip():
        return DEFAULT_MODEL_PRICE_PER_MTOK
    key = model.strip()
    if key in MODEL_PRICE_PER_MTOK:
        return MODEL_PRICE_PER_MTOK[key]
    low = key.lower()
    for name, price in MODEL_PRICE_PER_MTOK.items():
        if name.lower() in low or low in name.lower():
            return price
    return DEFAULT_MODEL_PRICE_PER_MTOK
