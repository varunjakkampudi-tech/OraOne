"""Per-turn voice latency for the Super Admin console (Monitoring page).

Reads existing voice-conversation data only: agent messages on
``voice`` conversations, newest first. The latency shown is the model
generation time recorded on the message metadata when the reply was
produced (``latency_ms``); turns recorded before that field existed —
or produced without a model call — report ``latency_ms: null`` and are
excluded from the summary, never estimated. With no voice turns at all
the summary is all-null and the console shows its empty state.

Privacy: transcript text, caller numbers and customer identity are
never returned — only ids, timestamps, the model name, reply length in
characters and the recorded latency.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.conversation import Conversation, ConversationChannel
from app.database.models.message import Message, MessageSender

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


class VoiceLatencyUnavailable(Exception):
    """The voice-conversation store could not be read (console shows 503)."""


def _latency_of(metadata: Any) -> Optional[int]:
    if not isinstance(metadata, dict):
        return None
    raw = metadata.get("latency_ms")
    # bool is an int subclass; a recorded True/False is not a latency.
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = int(raw)
    return value if value > 0 else None


def _percentile(sorted_values: list[int], pct: float) -> Optional[int]:
    if not sorted_values:
        return None
    rank = max(1, math.ceil(pct / 100 * len(sorted_values)))
    return sorted_values[rank - 1]


def summarise_latencies(values: list[int]) -> dict[str, Any]:
    """Summary over recorded latencies only; all-null when there are none."""
    if not values:
        return {
            "turns_with_latency": 0,
            "avg_latency_ms": None,
            "p50_latency_ms": None,
            "p95_latency_ms": None,
            "max_latency_ms": None,
        }
    ordered = sorted(values)
    return {
        "turns_with_latency": len(ordered),
        "avg_latency_ms": round(sum(ordered) / len(ordered), 1),
        "p50_latency_ms": _percentile(ordered, 50),
        "p95_latency_ms": _percentile(ordered, 95),
        "max_latency_ms": ordered[-1],
    }


async def voice_turn_latency(
    db: AsyncSession,
    *,
    limit: int = DEFAULT_LIMIT,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Newest voice agent turns with their recorded per-turn latency."""
    capped = max(1, min(MAX_LIMIT, int(limit)))
    stmt = (
        select(
            Message.id,
            Message.conversation_id,
            Message.created_at,
            Message.message,
            Message.metadata_,
            Conversation.organization_id,
        )
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.channel == ConversationChannel.voice)
        .where(Message.sender == MessageSender.agent)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(capped)
    )
    try:
        rows = (await db.execute(stmt)).all()
    except Exception as exc:  # noqa: BLE001 - surfaced as 503, never as empty
        raise VoiceLatencyUnavailable("voice latency store unreadable") from exc

    turns: list[dict[str, Any]] = []
    latencies: list[int] = []
    for row in rows:
        metadata = row.metadata_ if isinstance(row.metadata_, dict) else {}
        latency = _latency_of(metadata)
        if latency is not None:
            latencies.append(latency)
        model = metadata.get("model")
        generated = metadata.get("generated")
        turns.append(
            {
                "id": str(row.id),
                "conversation_id": str(row.conversation_id),
                "organization_id": str(row.organization_id),
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "latency_ms": latency,
                "model": model if isinstance(model, str) and model else None,
                "generated": generated if isinstance(generated, bool) else None,
                "reply_chars": len(row.message or ""),
            }
        )

    return {
        "generated_at": (now or datetime.now(timezone.utc)).isoformat(),
        "limit": capped,
        "turns_returned": len(turns),
        "summary": summarise_latencies(latencies),
        "turns": turns,
        "note": (
            "Latency is the model generation time recorded when each voice "
            "reply was produced. Turns without a recorded latency are "
            "listed with no value and excluded from the summary."
        ),
    }


__all__ = [
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "VoiceLatencyUnavailable",
    "summarise_latencies",
    "voice_turn_latency",
]
