"""Cost Optimization Engine."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.conversation import Conversation
from app.database.models.integration import Integration
from app.database.models.message import Message
from app.database.models.organization import Organization
from app.database.models.project import Project
from app.database.models.usage import UsageCounter
from app.services.platform_intelligence.common import (
    CHEAPER_MODEL,
    DEFAULT_MODEL_PRICE_PER_MTOK,
    KNOWLEDGE_SEARCH_PRICE,
    _count,
    _now,
    _price_for_model,
    _round,
    _scalar,
    log,
)


# --------------------------------------------------------------------------- #
# 1. Cost Optimization Engine                                                 #
# --------------------------------------------------------------------------- #
async def cost_optimization(session: AsyncSession, days: int = 30) -> dict[str, Any]:
    now = _now()
    since = now - timedelta(days=days)

    # --- Token spend, grouped by model from message metadata ---------------- #
    model_expr = func.coalesce(Message.metadata_["model"].astext, "unknown")
    by_model: list[dict[str, Any]] = []
    total_tokens = 0
    llm_cost = 0.0
    try:
        rows = (
            await session.execute(
                select(
                    model_expr,
                    func.sum(func.coalesce(Message.token_count, 0)),
                    func.count(Message.id),
                )
                .where(Message.created_at >= since)
                .group_by(model_expr)
                .order_by(func.sum(func.coalesce(Message.token_count, 0)).desc())
            )
        ).all()
        for model, tokens, msgs in rows:
            tokens = int(tokens or 0)
            price = _price_for_model(None if model == "unknown" else model)
            cost = (tokens / 1_000_000.0) * price
            total_tokens += tokens
            llm_cost += cost
            by_model.append(
                {
                    "model": model,
                    "tokens": tokens,
                    "messages": int(msgs or 0),
                    "price_per_mtok": price,
                    "cost": _round(cost, 4),
                }
            )
    except Exception as e:  # pragma: no cover
        log.warning("cost by_model failed: %s", e)

    # --- Knowledge search spend (approx from usage counters) ---------------- #
    knowledge_searches = await _scalar(
        session,
        select(func.coalesce(func.sum(UsageCounter.value), 0)).where(
            UsageCounter.metric.in_(
                ["knowledge_searches", "rag_queries", "vector_searches"]
            )
        ),
    )
    knowledge_cost = knowledge_searches * KNOWLEDGE_SEARCH_PRICE

    total_cost = llm_cost + knowledge_cost

    # --- Denominators ------------------------------------------------------- #
    convo_count = await _count(
        session,
        select(func.count(Conversation.id)).where(Conversation.started_at >= since),
    )
    customer_count = await _count(
        session,
        select(func.count(Organization.id)).where(Organization.deleted_at.is_(None)),
    )
    workspace_count = await _count(
        session, select(func.count(Project.id)).where(Project.deleted_at.is_(None))
    )
    integration_count = await _count(session, select(func.count(Integration.id)))

    # --- Per-provider rollup (LLM / knowledge) ------------------------------ #
    by_provider = [
        {
            "provider": "LLM (chat)",
            "cost": _round(llm_cost, 2),
            "share": _share(llm_cost, total_cost),
        },
        {
            "provider": "Knowledge / vector search",
            "cost": _round(knowledge_cost, 2),
            "share": _share(knowledge_cost, total_cost),
        },
    ]

    # --- Per-customer spend (top spenders by tokens) ------------------------ #
    by_customer: list[dict[str, Any]] = []
    try:
        rows = (
            await session.execute(
                select(
                    Organization.id,
                    Organization.name,
                    func.coalesce(func.sum(func.coalesce(Message.token_count, 0)), 0),
                )
                .join(Conversation, Conversation.organization_id == Organization.id)
                .join(Message, Message.conversation_id == Conversation.id)
                .where(Message.created_at >= since)
                .group_by(Organization.id, Organization.name)
                .order_by(func.sum(func.coalesce(Message.token_count, 0)).desc())
                .limit(10)
            )
        ).all()
        for oid, name, tokens in rows:
            tokens = int(tokens or 0)
            cost = (tokens / 1_000_000.0) * DEFAULT_MODEL_PRICE_PER_MTOK
            by_customer.append(
                {
                    "organization_id": str(oid),
                    "name": name,
                    "tokens": tokens,
                    "cost": _round(cost, 2),
                }
            )
    except Exception as e:  # pragma: no cover
        log.warning("cost by_customer failed: %s", e)

    # --- Revenue / margin (estimate from active subscriptions MRR) ---------- #
    monthly_burn = _round(total_cost * (30.0 / max(days, 1)), 2)
    # Revenue estimate: pull MRR from the existing billing aggregation lazily.
    mrr = await _estimate_mrr(session)
    gross_margin = _round(((mrr - monthly_burn) / mrr * 100.0), 1) if mrr > 0 else None
    profit_per_customer = (
        _round(((mrr - monthly_burn) / customer_count), 2) if customer_count else 0.0
    )

    # --- Recommendations ---------------------------------------------------- #
    recommendations = _cost_recommendations(by_model, total_tokens, gross_margin)

    return {
        "window_days": days,
        "totals": {
            "total_cost": _round(total_cost, 2),
            "llm_cost": _round(llm_cost, 2),
            "knowledge_cost": _round(knowledge_cost, 4),
            "total_tokens": total_tokens,
            "monthly_burn": monthly_burn,
            "mrr": _round(mrr, 2),
            "gross_margin": gross_margin,
            "profit_per_customer": profit_per_customer,
        },
        "unit_costs": {
            "per_conversation": _round(total_cost / convo_count, 4)
            if convo_count
            else 0.0,
            "per_customer": _round(total_cost / customer_count, 2)
            if customer_count
            else 0.0,
            "per_workspace": _round(total_cost / workspace_count, 2)
            if workspace_count
            else 0.0,
            "per_knowledge_search": KNOWLEDGE_SEARCH_PRICE,
            "per_integration": _round(total_cost / integration_count, 2)
            if integration_count
            else 0.0,
        },
        "by_model": by_model,
        "by_provider": by_provider,
        "by_customer": by_customer,
        "recommendations": recommendations,
        "price_book": {
            "default_model_per_mtok": DEFAULT_MODEL_PRICE_PER_MTOK,
        },
        "generated_at": now.isoformat(),
    }


def _share(part: float, whole: float) -> float:
    return _round((part / whole * 100.0), 1) if whole else 0.0


async def _estimate_mrr(session: AsyncSession) -> float:
    """Best-effort MRR estimate; reuses the platform_admin billing aggregation."""
    try:
        from app.services import platform_admin as pa

        data = await pa.billing(session)
        return float(data.get("mrr") or 0.0)
    except Exception:  # pragma: no cover
        return 0.0


def _cost_recommendations(
    by_model: list[dict[str, Any]], total_tokens: int, gross_margin: Optional[float]
) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []

    # Cheaper model substitutions for the heaviest spenders.
    for row in by_model[:5]:
        model = row["model"]
        cheaper = None
        for name, (alt, pct) in CHEAPER_MODEL.items():
            if name.lower() in str(model).lower():
                cheaper = (alt, pct)
                break
        if cheaper and row["cost"] > 0:
            alt, pct = cheaper
            recs.append(
                {
                    "type": "cheaper_model",
                    "title": f"Switch {model} → {alt}",
                    "detail": f"{model} is your costliest model. Routing low-risk turns to {alt} could cut that spend by ~{pct}%.",
                    "estimated_saving": _round(row["cost"] * pct / 100.0, 2),
                    "severity": "high" if row["cost"] > 50 else "medium",
                }
            )

    if total_tokens > 0:
        recs.append(
            {
                "type": "cache",
                "title": "Enable prompt/result caching",
                "detail": "System prompts and knowledge context repeat across turns. Provider prompt-caching avoids re-billing the static prefix.",
                "estimated_saving": None,
                "severity": "medium",
            }
        )
        recs.append(
            {
                "type": "prompt_optimization",
                "title": "Trim system prompts & few-shot examples",
                "detail": "Audit oversized system prompts; every 1k tokens trimmed × all turns compounds across the fleet.",
                "estimated_saving": None,
                "severity": "low",
            }
        )
        recs.append(
            {
                "type": "reduce_tokens",
                "title": "Cap context window & summarize history",
                "detail": "Summarize long conversation history instead of replaying every turn to keep token counts flat as chats grow.",
                "estimated_saving": None,
                "severity": "low",
            }
        )

    if gross_margin is not None and gross_margin < 60:
        recs.insert(
            0,
            {
                "type": "margin",
                "title": f"Gross margin is {gross_margin}% — below the 60% target",
                "detail": "Apply the cheaper-model and caching recommendations below, and review the heaviest customers for plan/price fit.",
                "estimated_saving": None,
                "severity": "high",
            },
        )

    return recs


# --------------------------------------------------------------------------- #
# 6. AI Quality Monitoring                                                    #
# --------------------------------------------------------------------------- #
