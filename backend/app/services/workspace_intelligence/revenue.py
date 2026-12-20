"""Revenue Attribution."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.lead import Lead


from app.services.workspace_intelligence.common import (
    AVG_DEAL_VALUE,
    _iso,
    _now,
    _round,
    log,
)


# --------------------------------------------------------------------------- #
# 13. Revenue Attribution                                                     #
# --------------------------------------------------------------------------- #
async def revenue_attribution(
    session: AsyncSession, org_id: uuid.UUID, days: int = 90
) -> dict[str, Any]:
    since = _now() - timedelta(days=days)

    # Pipeline value from leads, attributed by source channel + agent.
    by_channel: dict[str, dict[str, float]] = {}
    by_agent: dict[str, dict[str, Any]] = {}
    won_value = 0.0
    pipeline_value = 0.0
    total_leads = 0
    won_leads = 0

    try:
        rows = (
            await session.execute(
                select(
                    cast(Lead.source, String),
                    cast(Lead.status, String),
                    Lead.score,
                    Lead.agent_id,
                ).where(
                    Lead.organization_id == org_id,
                    Lead.deleted_at.is_(None),
                    Lead.created_at >= since,
                )
            )
        ).all()
    except Exception as e:  # pragma: no cover
        log.warning("revenue leads query failed: %s", e)
        rows = []

    for source, statusv, score, agent_id in rows:
        total_leads += 1
        ch = (source or "other").lower()
        # Expected value weighted by lead score, realized on won/converted.
        weight = (score or 0) / 100.0
        ev = AVG_DEAL_VALUE * max(0.1, weight)
        is_won = statusv in ("won", "converted")
        c = by_channel.setdefault(
            ch, {"leads": 0, "won": 0, "pipeline": 0.0, "revenue": 0.0}
        )
        c["leads"] += 1
        c["pipeline"] += ev
        pipeline_value += ev
        if is_won:
            c["won"] += 1
            c["revenue"] += AVG_DEAL_VALUE
            won_value += AVG_DEAL_VALUE
            won_leads += 1
        if agent_id:
            a = by_agent.setdefault(
                str(agent_id),
                {"agent_id": str(agent_id), "leads": 0, "won": 0, "revenue": 0.0},
            )
            a["leads"] += 1
            if is_won:
                a["won"] += 1
                a["revenue"] += AVG_DEAL_VALUE

    # Resolve agent names.
    agent_names: dict[str, str] = {}
    if by_agent:
        try:
            ids = [uuid.UUID(k) for k in by_agent.keys()]
            nrows = (
                await session.execute(
                    select(Agent.id, Agent.name).where(Agent.id.in_(ids))
                )
            ).all()
            agent_names = {str(i): n for i, n in nrows}
        except Exception:  # pragma: no cover
            pass

    channel_rows: list[dict[str, Any]] = [
        {
            "channel": k,
            "leads": v["leads"],
            "won": v["won"],
            "pipeline": _round(v["pipeline"]),
            "revenue": _round(v["revenue"]),
        }
        for k, v in by_channel.items()
    ]
    channels = sorted(
        channel_rows,
        key=lambda x: float(x["revenue"]),
        reverse=True,
    )
    agents = sorted(
        [
            {
                **v,
                "name": agent_names.get(v["agent_id"], "Agent"),
                "revenue": _round(v["revenue"]),
            }
            for v in by_agent.values()
        ],
        key=lambda x: x["revenue"],
        reverse=True,
    )[:10]

    return {
        "window_days": days,
        "totals": {
            "revenue": _round(won_value),
            "pipeline": _round(pipeline_value),
            "leads": total_leads,
            "won": won_leads,
            "win_rate": _round((won_leads / total_leads * 100) if total_leads else 0.0),
            "avg_deal_value": AVG_DEAL_VALUE,
        },
        "by_channel": channels,
        "by_agent": agents,
        "generated_at": _iso(_now()),
    }
