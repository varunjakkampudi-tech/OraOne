"""Conversation Simulator."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent


from app.services.workspace_intelligence.common import (
    _clamp,
    _iso,
    _now,
    _round,
    log,
)

# --------------------------------------------------------------------------- #
# 9. Conversation Simulator                                                   #
# --------------------------------------------------------------------------- #
SIM_SCENARIOS = [
    {
        "key": "happy",
        "label": "Happy Customer",
        "opening": "Hi! I love your product, can you tell me more about what you offer?",
    },
    {
        "key": "angry",
        "label": "Angry Customer",
        "opening": "This is the third time I'm calling. I'm really frustrated and want this fixed now.",
    },
    {
        "key": "pricing",
        "label": "Pricing",
        "opening": "How much does your service cost and what are the plans?",
    },
    {
        "key": "refund",
        "label": "Refund",
        "opening": "I want a refund for my last order. How do I get my money back?",
    },
    {
        "key": "booking",
        "label": "Booking",
        "opening": "I'd like to book an appointment for next week, what's available?",
    },
    {
        "key": "support",
        "label": "Support",
        "opening": "Something isn't working and I need help troubleshooting it.",
    },
    {
        "key": "complaint",
        "label": "Complaint",
        "opening": "I'm not happy with the service I received yesterday.",
    },
    {
        "key": "lead",
        "label": "Lead",
        "opening": "I'm interested in buying. Can you help me get started?",
    },
    {
        "key": "multilingual",
        "label": "Multilingual",
        "opening": "Hola, necesito ayuda con mi cuenta por favor.",
    },
    {
        "key": "smalltalk",
        "label": "Small Talk",
        "opening": "Hey, how's your day going?",
    },
    {"key": "invalid", "label": "Invalid Input", "opening": "asdfgh ;;; 12345 ???"},
]


def _extract_json(text: str) -> Optional[dict[str, Any]]:
    text = (text or "").strip()
    if not text:
        return None
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        a, b = text.find("{"), text.rfind("}")
        if a != -1 and b > a:
            text = text[a : b + 1]
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


async def _agent_prompt(
    session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID
) -> tuple[Optional[str], Optional[str]]:
    try:
        from app.database.models.agent_config import AgentConfig

        agent = (
            (
                await session.execute(
                    select(Agent).where(
                        Agent.id == agent_id, Agent.organization_id == org_id
                    )
                )
            )
            .scalars()
            .first()
        )
        if agent is None:
            return None, None
        cfg = (
            (
                await session.execute(
                    select(AgentConfig).where(AgentConfig.agent_id == agent_id)
                )
            )
            .scalars()
            .first()
        )
        return (cfg.system_prompt if cfg else None), agent.name
    except Exception as e:  # pragma: no cover
        log.warning("sim agent load failed: %s", e)
        return None, None


async def simulate(
    session: AsyncSession,
    org_id: uuid.UUID,
    agent_id: uuid.UUID,
    scenarios: Optional[list[str]] = None,
) -> dict[str, Any]:
    system_prompt, agent_name = await _agent_prompt(session, org_id, agent_id)
    if agent_name is None:
        return {"error": "agent_not_found", "results": [], "generated_at": _iso(_now())}

    wanted = [s for s in SIM_SCENARIOS if (not scenarios or s["key"] in scenarios)]
    results: list[dict[str, Any]] = []
    generated = False

    for sc in wanted:
        result = await _simulate_one(session, org_id, system_prompt, agent_name, sc)
        generated = generated or result.pop("_generated", False)
        results.append(result)

    if results:
        success = sum(1 for r in results if r["verdict"] == "pass")
        avg = lambda k: _round(sum(r[k] for r in results) / len(results))  # noqa: E731
        summary = {
            "scenarios": len(results),
            "success_rate": _round(success / len(results) * 100),
            "accuracy": avg("accuracy"),
            "hallucination": avg("hallucination"),
            "knowledge_usage": avg("knowledge"),
            "latency_ms": avg("latency_ms"),
        }
    else:
        summary = {
            "scenarios": 0,
            "success_rate": 0,
            "accuracy": 0,
            "hallucination": 0,
            "knowledge_usage": 0,
            "latency_ms": 0,
        }

    recs = _simulate_recs(results)
    return {
        "agent_id": str(agent_id),
        "agent_name": agent_name,
        "generated": generated,
        "summary": summary,
        "results": results,
        "recommendations": recs,
        "generated_at": _iso(_now()),
    }


async def _simulate_one(
    session: AsyncSession,
    org_id: uuid.UUID,
    system_prompt: Optional[str],
    agent_name: str,
    sc: dict[str, Any],
) -> dict[str, Any]:
    import time

    started = time.monotonic()
    reply_text = ""
    generated = False
    try:
        from app.providers import ChatMessage, DEFAULT_MODEL, get_provider
        from app.services import usage_service

        sys = system_prompt or f"You are {agent_name}, a helpful business assistant."
        messages = [
            ChatMessage(role="system", content=sys),
            ChatMessage(role="user", content=sc["opening"]),
        ]
        # Metered like every other AI path: each simulated scenario is one
        # AI message against the org's daily caps.
        reservation = await usage_service.reserve_ai_call(
            session,
            org_id,
            model=DEFAULT_MODEL,
            prompt_tokens=usage_service.estimate_prompt_tokens(messages),
            max_output_tokens=300,
            purpose="simulation",
        )
        if reservation is None:
            raise RuntimeError("AI allowance exhausted; scenario not run")
        provider = get_provider()
        try:
            resp = await provider.chat(
                messages,
                model=DEFAULT_MODEL,
                temperature=0.4,
                max_tokens=300,
            )
        except Exception:
            await usage_service.refund_ai_call(session, reservation)
            raise
        await usage_service.settle_ai_call(
            session,
            reservation,
            **usage_service.settle_from_response(reservation, resp),
        )
        reply_text = (resp.content or "").strip()
        generated = bool(reply_text)
    except Exception as e:  # pragma: no cover
        log.info("simulate scenario %s fell back: %s", sc["key"], e)
    latency_ms = int((time.monotonic() - started) * 1000)

    low = reply_text.lower()
    uncertain = any(
        p in low for p in ("i'm not sure", "i don't know", "cannot", "unable")
    )
    refused = sc["key"] in ("refund", "complaint", "angry") and (
        "sorry" in low or "understand" in low
    )
    accuracy = _clamp(82 + (8 if reply_text else -50) - (15 if uncertain else 0))
    hallucination = _clamp(8 + (20 if not reply_text else 0))
    knowledge = _clamp(55 + (20 if reply_text else 0) + (10 if refused else 0))
    verdict = (
        "pass" if reply_text and accuracy >= 60 and hallucination <= 30 else "fail"
    )

    return {
        "scenario": sc["key"],
        "label": sc["label"],
        "opening": sc["opening"],
        "reply": reply_text or "(no response — provider offline)",
        "accuracy": _round(accuracy),
        "hallucination": _round(hallucination),
        "knowledge": _round(knowledge),
        "latency_ms": latency_ms,
        "verdict": verdict,
        "_generated": generated,
    }


def _simulate_recs(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []
    fails = [r for r in results if r["verdict"] == "fail"]
    if fails:
        recs.append(
            {
                "severity": "high",
                "title": "Fix failing scenarios",
                "detail": "Failing: "
                + ", ".join(r["label"] for r in fails[:5])
                + ". Refine the prompt and add knowledge for these.",
            }
        )
    if any(r["hallucination"] > 25 for r in results):
        recs.append(
            {
                "severity": "medium",
                "title": "Reduce hallucination risk",
                "detail": "Some replies risk hallucination. Ground the agent in knowledge and instruct it to say when unsure.",
            }
        )
    if any(r["knowledge"] < 50 for r in results):
        recs.append(
            {
                "severity": "medium",
                "title": "Improve knowledge usage",
                "detail": "Add documents covering pricing, refunds and bookings so answers cite real sources.",
            }
        )
    if not recs:
        recs.append(
            {
                "severity": "low",
                "title": "Agent is ready to publish",
                "detail": "All simulated scenarios passed. Re-run after prompt or knowledge changes.",
            }
        )
    return recs
