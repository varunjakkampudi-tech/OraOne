"""Customer 360, journey and AI Confidence Heatmap."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.conversation import Conversation
from app.database.models.lead import Lead
from app.database.models.message import Message


from app.services.workspace_intelligence.common import (
    _clamp,
    _iso,
    _now,
    _round,
)


# --------------------------------------------------------------------------- #
# 14 / 12. Customer 360 + Journey                                             #
# --------------------------------------------------------------------------- #
async def customer_360(
    session: AsyncSession, org_id: uuid.UUID, query: str
) -> dict[str, Any]:
    """Resolve a customer by email/phone/name and assemble a unified profile."""
    query = (query or "").strip()
    out: dict[str, Any] = {"query": query, "found": False, "generated_at": _iso(_now())}
    if len(query) < 2:
        return out

    like = f"%{query}%"
    # Find candidate conversations / leads matching the identity.
    try:
        lead = (
            (
                await session.execute(
                    select(Lead)
                    .where(
                        Lead.organization_id == org_id,
                        Lead.deleted_at.is_(None),
                        or_(
                            Lead.email.ilike(like),
                            Lead.phone.ilike(like),
                            Lead.name.ilike(like),
                        ),
                    )
                    .order_by(Lead.created_at.desc())
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )
    except Exception:  # pragma: no cover
        lead = None

    try:
        convs = (
            (
                await session.execute(
                    select(Conversation)
                    .where(
                        Conversation.organization_id == org_id,
                        or_(
                            Conversation.customer_email.ilike(like),
                            Conversation.customer_phone.ilike(like),
                            Conversation.customer_name.ilike(like),
                        ),
                    )
                    .order_by(Conversation.started_at.desc())
                    .limit(50)
                )
            )
            .scalars()
            .all()
        )
    except Exception:  # pragma: no cover
        convs = []

    if lead is None and not convs:
        return out

    # Identity card.
    name = (
        (lead.name if lead else None)
        or next((c.customer_name for c in convs if c.customer_name), None)
        or query
    )
    email = (lead.email if lead else None) or next(
        (c.customer_email for c in convs if c.customer_email), None
    )
    phone = (lead.phone if lead else None) or next(
        (c.customer_phone for c in convs if c.customer_phone), None
    )

    channels_used = sorted(
        {
            str(c.channel.value if hasattr(c.channel, "value") else c.channel)
            for c in convs
        }
    )
    timeline = [
        {
            "type": "conversation",
            "channel": str(
                c.channel.value if hasattr(c.channel, "value") else c.channel
            ),
            "title": c.title
            or f"{str(c.channel.value if hasattr(c.channel, 'value') else c.channel)} conversation",
            "status": str(c.status.value if hasattr(c.status, "value") else c.status),
            "at": _iso(c.started_at),
            "duration_seconds": c.duration_seconds,
            "id": str(c.id),
        }
        for c in convs
    ]
    if lead:
        timeline.append(
            {
                "type": "lead",
                "channel": (lead.source or "other"),
                "title": f"Lead captured ({lead.status.value if hasattr(lead.status, 'value') else lead.status})",
                "status": str(
                    lead.status.value if hasattr(lead.status, "value") else lead.status
                ),
                "at": _iso(lead.created_at),
                "id": str(lead.id),
            }
        )
    timeline.sort(key=lambda x: x["at"] or "", reverse=True)

    return {
        "query": query,
        "found": True,
        "profile": {
            "name": name,
            "email": email,
            "phone": phone,
            "company": (lead.company if lead else None),
            "lead_score": (lead.score if lead else None),
            "lead_status": (
                str(lead.status.value if hasattr(lead.status, "value") else lead.status)
                if lead
                else None
            ),
            "temperature": (
                str(
                    lead.temperature.value
                    if hasattr(lead.temperature, "value")
                    else lead.temperature
                )
                if lead
                else None
            ),
            "intent": (lead.intent if lead else None),
        },
        "stats": {
            "conversations": len(convs),
            "channels": channels_used,
            "first_seen": _iso(min((c.started_at for c in convs), default=None))
            if convs
            else None,
            "last_seen": _iso(max((c.started_at for c in convs), default=None))
            if convs
            else None,
        },
        "timeline": timeline,
        "generated_at": _iso(_now()),
    }


# --------------------------------------------------------------------------- #
# 10. AI Confidence Heatmap                                                   #
# --------------------------------------------------------------------------- #
_PHASES = ["Greeting", "Intent", "Knowledge", "Pricing", "Booking", "Closing"]
_KW = {
    "Pricing": ("price", "cost", "fee", "plan", "quote", "$", "charge"),
    "Booking": ("book", "appointment", "schedule", "slot", "reserve", "demo"),
    "Closing": ("thank", "bye", "goodbye", "anything else", "have a"),
}


async def confidence_heatmap(
    session: AsyncSession, org_id: uuid.UUID, conversation_id: uuid.UUID
) -> dict[str, Any]:
    try:
        conv = (
            (
                await session.execute(
                    select(Conversation).where(
                        Conversation.id == conversation_id,
                        Conversation.organization_id == org_id,
                    )
                )
            )
            .scalars()
            .first()
        )
    except Exception:  # pragma: no cover
        conv = None
    if conv is None:
        return {"found": False, "generated_at": _iso(_now())}

    try:
        msgs = (
            (
                await session.execute(
                    select(Message)
                    .where(Message.conversation_id == conversation_id)
                    .order_by(Message.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
    except Exception:  # pragma: no cover
        msgs = []

    agent_msgs = [
        m for m in msgs if str(getattr(m.sender, "value", m.sender)) == "agent"
    ]
    timeline: list[dict[str, Any]] = []
    for i, m in enumerate(agent_msgs):
        txt = m.message or ""
        low = txt.lower()
        meta = m.metadata_ or {}
        has_src = bool(meta.get("sources"))
        # Heuristic per-turn confidence.
        base = 0.7 + (0.18 if has_src else 0.0)
        if any(
            m_ in low
            for m_ in ("i'm not sure", "i don't know", "cannot help", "unable to")
        ):
            base -= 0.35
        if "?" in txt and len(txt) < 40:
            base += 0.02
        length_factor = min(0.08, len(txt) / 1200)
        conf = _clamp((base + length_factor) * 100)
        # Phase tagging.
        phase = (
            "Greeting"
            if i == 0
            else "Closing"
            if i == len(agent_msgs) - 1
            else "Knowledge"
        )
        for ph, kws in _KW.items():
            if any(k in low for k in kws):
                phase = ph
                break
        timeline.append(
            {
                "index": i,
                "phase": phase,
                "confidence": _round(conf),
                "has_sources": has_src,
                "preview": txt[:120],
            }
        )

    # Aggregate per phase.
    by_phase: dict[str, list[float]] = {}
    for seg in timeline:
        by_phase.setdefault(str(seg["phase"]), []).append(float(seg["confidence"]))
    phases = [
        {
            "phase": p,
            "confidence": _round(sum(by_phase[p]) / len(by_phase[p]))
            if by_phase.get(p)
            else None,
        }
        for p in _PHASES
    ]
    overall = (
        _round(sum(float(s["confidence"]) for s in timeline) / len(timeline))
        if timeline
        else 0.0
    )

    return {
        "found": True,
        "conversation_id": str(conversation_id),
        "channel": str(getattr(conv.channel, "value", conv.channel)),
        "overall": overall,
        "phases": phases,
        "timeline": timeline,
        "turns": len(agent_msgs),
        "generated_at": _iso(_now()),
    }
