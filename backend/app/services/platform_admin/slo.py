"""Availability and latency SLOs for the Super Admin console (section 17).

The targets are the ones the platform already runs against, stated in
one place instead of implied by separate alert thresholds:

* **Availability** — at least 99.5% of observed requests must not be
  server (5xx) errors. This is exactly the existing error-rate target
  (``ERROR_RATE_TARGET_PCT``: 5xx below 0.5% of requests) restated as
  an availability figure, so the two can never drift apart.
* **Latency** — the mean measured response duration must stay at or
  below the latency alert threshold
  (``ORAONE_LATENCY_ALERT_THRESHOLD_MS``, default 1000ms; ``0``
  disables latency alerting and reports the latency SLO as disabled).

Measurement is the persisted hourly request buckets
(``request_hourly_buckets``, migrations ``0091``/``0097``) over
trailing 24-hour, 7-day and 30-day windows, with the error budget the
availability target allows in each window and how much of it the
recorded 5xx responses have consumed.

Honest limits, also returned to the console: this is
*request-success* availability measured from inside the platform, not
an external uptime probe — downtime during which no request reaches
the platform is invisible here, and client (4xx) responses count as
available because the server answered. A window with no recorded
requests is ``no_data``, never 100%. Buckets exist only for hours a
worker flushed, so a window that predates bucket recording (or the
30-day window early in the platform's life) covers less than its
label; ``bucket_count`` against ``window_hours`` shows the coverage.
Latency is a mean over recorded duration samples only — no
percentile/tail figure exists yet. Nothing here is a public uptime
claim.

Reached only through ``get_platform_admin``; the route audit-logs the
read. Aggregates only — no paths, actors or tenant data.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.operational_alerts import latency_threshold_ms_from_env
from app.services.platform_admin.common import _now
from app.services.platform_admin.console import ERROR_RATE_TARGET_PCT, error_rate_pct

#: Availability target: the complement of the error-rate target, so
#: "5xx below 0.5%" and "availability at least 99.5%" are one target.
AVAILABILITY_TARGET_PCT = round(100.0 - ERROR_RATE_TARGET_PCT, 3)

#: (key, label, trailing hourly buckets) per reported window. Buckets
#: are pruned after 90 days, so 30 days is well inside retention.
SLO_WINDOWS = (
    ("last_24h", "Last 24 hours", 24),
    ("last_7d", "Last 7 days", 24 * 7),
    ("last_30d", "Last 30 days", 24 * 30),
)

NOTES = [
    "Availability is request-success measured from persisted hourly "
    "request buckets inside the platform, not an external uptime "
    "probe: downtime during which no request reaches the platform "
    "is not visible here, and client (4xx) responses count as "
    "available because the server answered.",
    "A window with no recorded requests reports no data, never "
    "100%. Buckets exist only for hours a worker flushed, so a "
    "window that predates bucket recording covers less than its "
    "label; bucket count against window hours shows the coverage.",
    "Latency is the mean of recorded response-duration samples "
    "against the alert threshold; no percentile or tail figure is "
    "recorded yet, and responses without a duration sample (older "
    "buckets) are excluded rather than counted as zero.",
    "These are internal operating targets, not a public uptime commitment.",
]


def slo_window(
    totals: Optional[dict[str, Any]],
    *,
    latency_threshold_ms: Optional[int],
) -> dict[str, Any]:
    """One window's SLO verdict from its persisted-bucket totals.

    ``totals=None`` means the buckets could not be read at all
    (``unavailable``), which is distinct from a readable empty window
    (``no_data``); neither is dressed up as meeting the target.
    """
    if totals is None:
        return {
            "status": "unavailable",
            "total_requests": None,
            "server_errors": None,
            "availability_pct": None,
            "error_rate_pct": None,
            "error_budget_allowed_errors": None,
            "error_budget_consumed_pct": None,
            "error_budget_remaining_errors": None,
            "latency_status": "unavailable",
            "latency_sample_count": None,
            "avg_latency_ms": None,
            "latency_max_ms": None,
            "bucket_count": None,
            "window_hours": None,
            "window_start": None,
            "latest_bucket_start": None,
        }
    total = int(totals.get("total_requests") or 0)
    errors = int(totals.get("server_errors") or 0)
    rate = error_rate_pct(errors, total)
    availability = None if rate is None else round(100.0 - rate, 3)
    # Error budget: the 5xx count the target permits at this volume.
    # Kept fractional (a small window may allow less than one error)
    # instead of rounding the allowance up or down into a claim.
    allowed = round(total * ERROR_RATE_TARGET_PCT / 100.0, 2) if total > 0 else None
    consumed = round(errors / allowed * 100.0, 1) if allowed else None
    remaining = round(allowed - errors, 2) if allowed is not None else None
    if total <= 0:
        status = "no_data"
    elif rate is not None and rate < ERROR_RATE_TARGET_PCT:
        status = "met"
    else:
        status = "breached"

    samples = int(totals.get("latency_sample_count") or 0)
    avg_latency = totals.get("avg_latency_ms")
    if latency_threshold_ms is None:
        latency_status = "disabled"
    elif samples <= 0 or avg_latency is None:
        latency_status = "no_data"
    elif float(avg_latency) <= latency_threshold_ms:
        latency_status = "met"
    else:
        latency_status = "breached"
    return {
        "status": status,
        "total_requests": total,
        "server_errors": errors,
        "availability_pct": availability,
        "error_rate_pct": rate,
        "error_budget_allowed_errors": allowed,
        "error_budget_consumed_pct": consumed,
        "error_budget_remaining_errors": remaining,
        "latency_status": latency_status,
        "latency_sample_count": samples,
        "avg_latency_ms": avg_latency,
        "latency_max_ms": int(totals.get("latency_max_ms") or 0) if samples else None,
        "bucket_count": int(totals.get("bucket_count") or 0),
        "window_hours": int(totals.get("window_hours") or 0),
        "window_start": totals.get("window_start"),
        "latest_bucket_start": totals.get("latest_bucket_start"),
    }


async def slo_overview(
    session: AsyncSession,
    *,
    now: Optional[datetime] = None,
    env: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """SLO targets with measured windows, for platform administrators."""
    from app.services.request_buckets import flush_pending, persisted_totals

    reference = now or _now()
    threshold = latency_threshold_ms_from_env(env)
    # Include this worker's latest requests, as the console-health
    # read does; fail-open, other workers lag by at most one batch.
    await flush_pending()
    windows = []
    for key, label, hours in SLO_WINDOWS:
        totals = await persisted_totals(session, now=reference, hours=hours)
        windows.append(
            {
                "key": key,
                "label": label,
                **slo_window(totals, latency_threshold_ms=threshold),
            }
        )
    return {
        "generated_at": reference.isoformat(),
        "targets": {
            "availability_target_pct": AVAILABILITY_TARGET_PCT,
            "error_rate_target_pct": ERROR_RATE_TARGET_PCT,
            "latency_threshold_ms": threshold,
            "latency_target": (
                "mean measured response duration at or below the "
                "latency alert threshold"
                if threshold is not None
                else "disabled (latency alert threshold set to 0)"
            ),
        },
        "windows": windows,
        "notes": list(NOTES),
    }
