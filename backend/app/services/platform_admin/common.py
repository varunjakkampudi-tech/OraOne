"""Shared helpers for the platform-admin package (logging, host metrics,
defensive counts, MRR). Import from ``app.services.platform_admin``
unless you are working inside the package.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.billing import Plan, Subscription


log = logging.getLogger("app.super_admin")

try:  # optional host metrics
    import psutil

    _HAS_PSUTIL = True
except Exception:  # pragma: no cover
    psutil = None
    _HAS_PSUTIL = False


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _count(session: AsyncSession, stmt) -> int:
    try:
        return int(await session.scalar(stmt) or 0)
    except Exception as e:  # pragma: no cover
        log.warning("platform count failed: %s", e)
        return 0


def _enum_val(v: Any) -> Any:
    return getattr(v, "value", v)


async def _mrr_cents(session: AsyncSession) -> int:
    """Monthly recurring revenue in cents from active/trialing subscriptions."""
    try:
        rows = (
            await session.execute(
                select(
                    Plan.price_cents,
                    Plan.price_cents_yearly,
                    Subscription.billing_cycle,
                )
                .join(Plan, Plan.id == Subscription.plan_id)
                .where(cast(Subscription.status, String).in_(["active", "past_due"]))
            )
        ).all()
    except Exception as e:
        log.warning("mrr query failed: %s", e)
        return 0
    total = 0
    for monthly, yearly, cycle in rows:
        cyc = _enum_val(cycle)
        if cyc == "yearly" and yearly:
            total += int(yearly) // 12
        else:
            total += int(monthly or 0)
    return total


def _host_metrics() -> dict[str, Any]:
    if not _HAS_PSUTIL:
        return {"cpu": None, "ram": None, "disk": None, "source": "unavailable"}
    try:
        vm = psutil.virtual_memory()
        du = psutil.disk_usage("/")
        return {
            "cpu": round(psutil.cpu_percent(interval=None), 1),
            "ram": round(vm.percent, 1),
            "disk": round(du.percent, 1),
            "source": "psutil",
        }
    except Exception:  # pragma: no cover
        return {"cpu": None, "ram": None, "disk": None, "source": "error"}


def _platform_health(error_rate: float) -> dict[str, Any]:
    if error_rate >= 5:
        status_ = "degraded"
    elif error_rate >= 1:
        status_ = "watch"
    else:
        status_ = "operational"
    return {"status": status_, "error_rate": error_rate}
