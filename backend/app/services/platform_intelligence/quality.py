"""AI Quality Monitoring and Self-Improvement."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Sequence

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.conversation import Conversation
from app.database.models.message import Message
from app.database.models.organization import Organization
from app.services.platform_intelligence.common import (
    _count,
    _now,
    _round,
    log,
)


_NEG_WORDS = (
    "angry",
    "terrible",
    "useless",
    "hate",
    "refund",
    "cancel",
    "complaint",
    "frustrat",
    "worst",
    "stupid",
)
_POS_WORDS = (
    "thank",
    "great",
    "perfect",
    "awesome",
    "love",
    "helpful",
    "excellent",
    "amazing",
)
_FALLBACK_MARKERS = (
    "i'm not sure",
    "i am not sure",
    "i don't know",
    "i do not know",
    "cannot help",
    "can't help",
    "unable to",
    "no information",
    "couldn't find",
    "as an ai",
)


async def quality_monitoring(session: AsyncSession, limit: int = 60) -> dict[str, Any]:
    now = _now()
    since = now - timedelta(days=30)

    rows: Sequence[Any] = []
    try:
        rows = (
            await session.execute(
                select(
                    Conversation.id,
                    Conversation.organization_id,
                    Conversation.agent_id,
                    cast(Conversation.channel, String),
                    Conversation.started_at,
                    Organization.name,
                    Agent.name,
                )
                .outerjoin(
                    Organization, Organization.id == Conversation.organization_id
                )
                .outerjoin(Agent, Agent.id == Conversation.agent_id)
                .where(Conversation.started_at >= since)
                .order_by(Conversation.started_at.desc())
                .limit(limit)
            )
        ).all()
    except Exception as e:  # pragma: no cover
        log.warning("quality rows failed: %s", e)

    scored: list[dict[str, Any]] = []
    agg = {
        "quality": 0.0,
        "accuracy": 0.0,
        "hallucination": 0.0,
        "knowledge": 0.0,
        "confidence": 0.0,
        "grammar": 0.0,
        "csat": 0.0,
    }
    escalate = 0

    for cid, oid, aid, channel, started, org_name, agent_name in rows:
        s = await _score_conversation(session, cid)
        s.update(
            {
                "conversation_id": str(cid),
                "organization_name": org_name,
                "agent_name": agent_name,
                "channel": channel,
                "started_at": started.isoformat() if started else None,
            }
        )
        scored.append(s)
        for k in agg:
            agg[k] += s.get(k, 0)
        if s.get("escalation_recommended"):
            escalate += 1

    n = max(len(scored), 1)
    averages = {k: _round(v / n, 1) for k, v in agg.items()}
    distribution = {
        "excellent": sum(1 for s in scored if s["quality"] >= 85),
        "good": sum(1 for s in scored if 70 <= s["quality"] < 85),
        "fair": sum(1 for s in scored if 50 <= s["quality"] < 70),
        "poor": sum(1 for s in scored if s["quality"] < 50),
    }
    scored.sort(key=lambda s: s["quality"])
    return {
        "sample_size": len(scored),
        "averages": averages,
        "distribution": distribution,
        "escalations_recommended": escalate,
        "lowest_quality": scored[:12],
        "generated_at": now.isoformat(),
    }


async def _score_conversation(session: AsyncSession, conversation_id) -> dict[str, Any]:
    """Heuristic, explainable per-conversation quality scoring (0-100)."""
    try:
        msgs = (
            await session.execute(
                select(cast(Message.sender, String), Message.message, Message.metadata_)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.asc())
                .limit(200)
            )
        ).all()
    except Exception:  # pragma: no cover
        msgs = []

    agent_msgs = [m for m in msgs if m[0] == "agent"]
    cust_msgs = [m for m in msgs if m[0] == "customer"]
    text_all = " ".join((m[1] or "") for m in msgs).lower()
    agent_text = " ".join((m[1] or "") for m in agent_msgs).lower()

    has_sources = any(
        isinstance(m[2], dict) and m[2].get("sources") for m in agent_msgs
    )
    fallback_hits = sum(1 for marker in _FALLBACK_MARKERS if marker in agent_text)
    neg = sum(text_all.count(w) for w in _NEG_WORDS)
    pos = sum(text_all.count(w) for w in _POS_WORDS)
    answered = len(agent_msgs) > 0
    responsive = len(agent_msgs) >= max(1, len(cust_msgs) - 1)

    knowledge = 90 if has_sources else (55 if answered else 20)
    hallucination = max(
        0, 100 - (0 if has_sources else 25) - fallback_hits * 10
    )  # higher = safer
    accuracy = max(20, min(100, 70 + (15 if has_sources else 0) - fallback_hits * 12))
    confidence = max(20, min(100, 75 - fallback_hits * 15 + (10 if has_sources else 0)))
    grammar = 95 if agent_text else 50  # model output is generally well-formed
    csat = max(10, min(100, 70 + pos * 8 - neg * 12 + (10 if responsive else 0)))
    quality = max(
        5,
        min(
            100,
            round(
                knowledge * 0.25
                + accuracy * 0.25
                + confidence * 0.2
                + csat * 0.2
                + grammar * 0.1
            ),
        ),
    )
    escalation = (neg >= 2) or (fallback_hits >= 2) or (csat < 35) or (not answered)
    lead_likely = pos >= 1 and neg == 0 and len(cust_msgs) >= 2

    return {
        "quality": quality,
        "accuracy": accuracy,
        "hallucination": hallucination,
        "knowledge": knowledge,
        "confidence": confidence,
        "grammar": grammar,
        "csat": csat,
        "escalation_recommended": bool(escalation),
        "lead_predicted": bool(lead_likely),
        "messages": len(msgs),
    }


# --------------------------------------------------------------------------- #
# 7. AI Self-Improvement                                                      #
# --------------------------------------------------------------------------- #
async def self_improvement(session: AsyncSession) -> dict[str, Any]:
    now = _now()
    since = now - timedelta(days=30)

    # Frequently-asked: cluster first customer messages by normalized prefix.
    faqs: list[dict[str, Any]] = []
    try:
        rows = (
            await session.execute(
                select(
                    func.lower(func.substr(Message.message, 1, 60)),
                    func.count(Message.id),
                )
                .where(
                    Message.created_at >= since,
                    cast(Message.sender, String) == "customer",
                )
                .group_by(func.lower(func.substr(Message.message, 1, 60)))
                .order_by(func.count(Message.id).desc())
                .limit(12)
            )
        ).all()
        faqs = [
            {"question": (q or "").strip(), "count": int(c or 0)}
            for q, c in rows
            if (q or "").strip()
        ]
    except Exception as e:  # pragma: no cover
        log.warning("self_improvement faqs failed: %s", e)

    # Failed responses: agent messages containing fallback markers.
    failed = 0
    try:
        conds = [func.lower(Message.message).like(f"%{m}%") for m in _FALLBACK_MARKERS]
        failed = await _count(
            session,
            select(func.count(Message.id)).where(
                Message.created_at >= since,
                cast(Message.sender, String) == "agent",
                or_(*conds),
            ),
        )
    except Exception as e:  # pragma: no cover
        log.warning("self_improvement failed-count failed: %s", e)

    # Missing knowledge: agent answers with no cited sources.
    answered = await _count(
        session,
        select(func.count(Message.id)).where(
            Message.created_at >= since, cast(Message.sender, String) == "agent"
        ),
    )
    with_sources = await _count(
        session,
        select(func.count(Message.id)).where(
            Message.created_at >= since,
            cast(Message.sender, String) == "agent",
            Message.metadata_["sources"].isnot(None),
        ),
    )
    missing_knowledge = max(0, answered - with_sources)

    suggestions = []
    if failed > 0:
        suggestions.append(
            {
                "area": "knowledge",
                "title": "Close knowledge gaps",
                "detail": f"{failed} answers fell back to 'I don't know'. Add docs/FAQs covering those topics so the agent can answer.",
                "severity": "high" if failed > 20 else "medium",
            }
        )
    if missing_knowledge > 0 and answered:
        pct = round(missing_knowledge / answered * 100)
        suggestions.append(
            {
                "area": "knowledge",
                "title": "Increase grounded answers",
                "detail": f"{pct}% of answers cited no source. Expand the knowledge base or lower retrieval thresholds to ground more replies.",
                "severity": "medium",
            }
        )
    if faqs:
        suggestions.append(
            {
                "area": "prompt",
                "title": "Pre-empt the top questions",
                "detail": "Add the most-asked questions to the agent greeting or a quick-replies menu to deflect repeat work.",
                "severity": "low",
            }
        )
    return {
        "window_days": 30,
        "frequently_asked": faqs,
        "failed_responses": failed,
        "answered_messages": answered,
        "grounded_messages": with_sources,
        "missing_knowledge_estimate": missing_knowledge,
        "suggestions": suggestions,
        "generated_at": now.isoformat(),
    }


# --------------------------------------------------------------------------- #
# 14. AI Benchmarking                                                         #
# --------------------------------------------------------------------------- #
# Static industry baselines for comparison context.
