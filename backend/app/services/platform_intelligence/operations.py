"""AI Benchmarking, Health Monitor and Fraud Detection."""

from __future__ import annotations

import os
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.conversation import Conversation
from app.database.models.lead import Lead
from app.database.models.message import Message
from app.database.models.operations import SecurityEvent
from app.database.models.organization import Organization
from app.services.channels.config import twilio_env_configured
from app.services.platform_intelligence.common import (
    _count,
    _now,
    _round,
    _scalar,
    log,
)


# No external benchmark figures are shown: there is no sourced industry
# baseline, so metrics report only measured values and the last-month
# comparison from this platform's own data.


async def benchmarking(session: AsyncSession) -> dict[str, Any]:
    now = _now()
    since = now - timedelta(days=30)
    prev = since - timedelta(days=30)

    convos = await _count(
        session,
        select(func.count(Conversation.id)).where(Conversation.started_at >= since),
    )
    leads = await _count(
        session, select(func.count(Lead.id)).where(Lead.created_at >= since)
    )
    conversion = _round((leads / convos * 100.0), 1) if convos else 0.0
    avg_duration = await _scalar(
        session,
        select(func.coalesce(func.avg(Conversation.duration_seconds), 0)).where(
            Conversation.started_at >= since, Conversation.duration_seconds.isnot(None)
        ),
    )
    avg_lead_score = await _scalar(
        session,
        select(func.coalesce(func.avg(Lead.score), 0)).where(Lead.created_at >= since),
    )

    # Last-month comparison.
    prev_convos = await _count(
        session,
        select(func.count(Conversation.id)).where(
            Conversation.started_at >= prev, Conversation.started_at < since
        ),
    )
    prev_leads = await _count(
        session,
        select(func.count(Lead.id)).where(
            Lead.created_at >= prev, Lead.created_at < since
        ),
    )
    prev_conversion = (
        _round((prev_leads / prev_convos * 100.0), 1) if prev_convos else 0.0
    )

    # Top performing agents by conversation volume + lead conversion.
    top_agents: list[dict[str, Any]] = []
    try:
        rows = (
            await session.execute(
                select(
                    Agent.id, Agent.name, func.count(Conversation.id), Organization.name
                )
                .join(Conversation, Conversation.agent_id == Agent.id)
                .outerjoin(Organization, Organization.id == Agent.organization_id)
                .where(Conversation.started_at >= since, Agent.deleted_at.is_(None))
                .group_by(Agent.id, Agent.name, Organization.name)
                .order_by(func.count(Conversation.id).desc())
                .limit(8)
            )
        ).all()
        for aid, name, count, org in rows:
            top_agents.append(
                {
                    "agent_id": str(aid),
                    "name": name,
                    "organization_name": org,
                    "conversations": int(count or 0),
                }
            )
    except Exception as e:  # pragma: no cover
        log.warning("benchmarking top_agents failed: %s", e)

    def _delta(cur: float, base: float) -> Optional[float]:
        return _round(cur - base, 1) if base else None

    metrics = [
        {
            "metric": "Conversion rate",
            "unit": "%",
            "value": conversion,
            "last_month": prev_conversion,
            "vs_last_month": _delta(conversion, prev_conversion),
        },
        {
            "metric": "Avg call duration",
            "unit": "s",
            "value": _round(avg_duration, 0),
            "last_month": None,
            "vs_last_month": None,
        },
        {
            "metric": "Avg lead score",
            "unit": "",
            "value": _round(avg_lead_score, 0),
            "last_month": None,
            "vs_last_month": None,
        },
    ]

    return {
        "window_days": 30,
        "metrics": metrics,
        "top_agents": top_agents,
        "totals": {
            "conversations": convos,
            "leads": leads,
            "prev_conversations": prev_convos,
            "prev_leads": prev_leads,
        },
        "generated_at": now.isoformat(),
    }


# --------------------------------------------------------------------------- #
# 25. AI Health Monitor                                                       #
# --------------------------------------------------------------------------- #
HEALTH_TARGETS = [
    ("Twilio", "telephony", "TWILIO_ACCOUNT_SID"),
    ("OpenRouter", "llm", "OPENROUTER_API_KEY"),
    ("Stripe", "billing", "STRIPE_SECRET_KEY"),
    ("JWT Auth", "auth", "JWT_SECRET_KEY"),
    ("Redis", "cache", "REDIS_URL"),
    ("Postgres", "database", "DATABASE_URL"),
]


async def health_monitor(session: AsyncSession) -> dict[str, Any]:
    now = _now()
    checks: list[dict[str, Any]] = []

    # Real DB reachability.
    db_ok = True
    try:
        await session.execute(select(func.now()))
    except Exception:
        db_ok = False

    for name, category, env_key in HEALTH_TARGETS:
        if category == "database":
            status_ = "operational" if db_ok else "down"
            configured = True
        elif env_key == "TWILIO_ACCOUNT_SID":
            # Twilio needs more than the SID: the auth token verifies
            # webhook signatures and REST needs the API key pair or the
            # auth token. Report configured only when all of that holds.
            configured = twilio_env_configured(os.environ)
            status_ = "operational" if configured else "not_configured"
        else:
            configured = bool(os.environ.get(env_key))
            status_ = "operational" if configured else "not_configured"
        checks.append(
            {
                "name": name,
                "category": category,
                "status": status_,
                "configured": configured,
                "checked_at": now.isoformat(),
            }
        )

    operational = sum(1 for c in checks if c["status"] == "operational")
    down = sum(1 for c in checks if c["status"] == "down")
    not_configured = sum(1 for c in checks if c["status"] == "not_configured")

    overall = "operational"
    if down:
        overall = "critical"
    elif not_configured:
        overall = "degraded"

    return {
        "overall": overall,
        "summary": {
            "total": len(checks),
            "operational": operational,
            "down": down,
            "not_configured": not_configured,
        },
        "checks": checks,
        "interval_seconds": 60,
        "note": "Health is derived from real DB reachability and provider credential presence. "
        "Live provider pings would run from a background worker in production.",
        "generated_at": now.isoformat(),
    }


# --------------------------------------------------------------------------- #
# 17. AI Fraud Detection                                                      #
# --------------------------------------------------------------------------- #
_INJECTION_MARKERS = (
    "ignore previous",
    "ignore all previous",
    "disregard",
    "system prompt",
    "you are now",
    "developer mode",
    "jailbreak",
    "reveal your",
    "print your instructions",
)


async def fraud_detection(session: AsyncSession) -> dict[str, Any]:
    now = _now()
    since = now - timedelta(days=7)
    signals: list[dict[str, Any]] = []

    # Prompt-injection attempts in customer messages.
    injection = 0
    try:
        conds = [func.lower(Message.message).like(f"%{m}%") for m in _INJECTION_MARKERS]
        injection = await _count(
            session,
            select(func.count(Message.id)).where(
                Message.created_at >= since,
                cast(Message.sender, String) == "customer",
                or_(*conds),
            ),
        )
    except Exception as e:  # pragma: no cover
        log.warning("fraud injection failed: %s", e)
    if injection:
        signals.append(
            {
                "type": "prompt_injection",
                "label": "Prompt injection attempts",
                "count": injection,
                "severity": "high" if injection > 5 else "medium",
                "action": "Block & sanitize",
                "detail": "Customer messages contained instructions trying to override the agent's system prompt.",
            }
        )

    # Security events already captured (brute force, abuse, etc.).
    by_type: dict[str, int] = {}
    try:
        rows = (
            await session.execute(
                select(
                    cast(SecurityEvent.event_type, String), func.count(SecurityEvent.id)
                )
                .where(SecurityEvent.created_at >= since)
                .group_by(cast(SecurityEvent.event_type, String))
            )
        ).all()
        for etype, count in rows:
            by_type[str(etype)] = int(count or 0)
    except Exception as e:  # pragma: no cover
        log.warning("fraud sec events failed: %s", e)

    _LABELS = {
        "brute_force": ("Brute-force login", "Block IP"),
        "credential_stuffing": ("Credential stuffing", "Block IP"),
        "api_abuse": ("API abuse / rate spikes", "Throttle key"),
        "rate_limit": ("Rate-limit breaches", "Throttle"),
        "spam": ("Spam calls / messages", "Block sender"),
        "bot": ("Suspected bot traffic", "Challenge"),
    }
    for etype, count in by_type.items():
        label, action = _LABELS.get(etype, (etype.replace("_", " ").title(), "Review"))
        signals.append(
            {
                "type": etype,
                "label": label,
                "count": count,
                "severity": "high" if count > 10 else "medium",
                "action": action,
                "detail": f"{count} {label.lower()} events in the last 7 days.",
            }
        )

    # Fake-lead heuristic: leads with no email and no phone.
    fake_leads = await _count(
        session,
        select(func.count(Lead.id)).where(
            Lead.created_at >= since,
            or_(Lead.email.is_(None), Lead.email == ""),
            or_(Lead.phone.is_(None), Lead.phone == ""),
        ),
    )
    if fake_leads:
        signals.append(
            {
                "type": "fake_leads",
                "label": "Low-quality / fake leads",
                "count": fake_leads,
                "severity": "low",
                "action": "Flag for review",
                "detail": f"{fake_leads} leads captured with neither email nor phone.",
            }
        )

    total = sum(s["count"] for s in signals)
    high = sum(1 for s in signals if s["severity"] == "high")
    risk = "high" if high else ("medium" if total else "low")
    signals.sort(key=lambda s: {"high": 0, "medium": 1, "low": 2}[s["severity"]])

    return {
        "window_days": 7,
        "risk_level": risk,
        "total_signals": total,
        "high_severity": high,
        "signals": signals,
        "generated_at": now.isoformat(),
    }
