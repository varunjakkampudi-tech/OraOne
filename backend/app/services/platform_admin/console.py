"""Super Admin console health: one honest, real-data operations snapshot.

Every number here is computed from a real store (``error_events``,
``request_hourly_buckets``, ``messages``,
``workflows``/``workflow_runs``, ``security_events``, ``invoices``,
``contact_submissions``) or, as a labelled fallback, from the
in-process request counters stamped by
``app.middleware.request_context``. Where a figure cannot be known
(no requests in the persisted buckets or since process start, no backup
directory visible to this process, no stored per-message AI cost) the
field is ``None``/``not_configured`` with an explanatory note — never a
fabricated zero dressed up as a measurement.

Reached only through ``get_platform_admin`` (platform role re-checked
server-side, RLS service context stamped); the route audit-logs the read.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import Float, String, cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.ai_auxiliary_call import AiAuxiliaryCall
from app.database.models.billing import Invoice
from app.database.models.contact import ContactSubmission
from app.database.models.error_event import ErrorEvent
from app.database.models.message import Message, MessageSender
from app.database.models.operations import SecurityEvent
from app.database.models.workflow import Workflow, WorkflowRun
from app.services.platform_admin.backup_records import backup_record_summary
from app.services.platform_admin.common import _count, _host_metrics, _now, log
from app.services.worker_heartbeat import worker_status_summary

#: Platform error-rate target: server (5xx) errors must stay below this
#: share of observed requests.
ERROR_RATE_TARGET_PCT = 0.5


def error_rate_pct(errors: int, total: int) -> Optional[float]:
    """5xx share as a percentage, or ``None`` when nothing was observed.

    Returning 0.0 for an empty window would claim a measurement that was
    never made, so callers must render ``None`` as "no data yet".
    """
    if total <= 0:
        return None
    return round((errors / total) * 100, 3)


def process_request_metrics(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Summarise the in-process HTTP counters from a metrics snapshot.

    Counters are per worker process and reset on restart; the response
    says so instead of presenting them as platform-wide history.
    """
    counters = snapshot.get("counters") or {}
    series = counters.get("http_requests_total") or []
    by_class: dict[str, int] = {}
    if isinstance(series, list):
        for entry in series:
            labels = entry.get("labels") or {}
            klass = str(labels.get("status_class") or "unknown")
            by_class[klass] = by_class.get(klass, 0) + int(entry.get("value") or 0)
    total = sum(by_class.values())
    server_errors = by_class.get("5xx", 0)
    rate = error_rate_pct(server_errors, total)
    histogram = (snapshot.get("histograms") or {}).get("http_request_duration_ms") or {}
    return {
        "scope": "this worker process since it started; resets on restart",
        "requests_observed": total,
        "by_status_class": by_class,
        "server_errors_observed": server_errors,
        "error_rate_pct": rate,
        "error_rate_target_pct": ERROR_RATE_TARGET_PCT,
        "within_target": None if rate is None else rate < ERROR_RATE_TARGET_PCT,
        "avg_duration_ms": histogram.get("avg"),
    }


PERSISTED_SCOPE = (
    "all workers, persisted hourly buckets (UTC); each worker flushes "
    "at least every 10 seconds or 50 requests"
)


def _window_rate(window: dict[str, Any]) -> dict[str, Any]:
    """Add the target comparison to one persisted-bucket window."""
    total = int(window.get("total_requests") or 0)
    errors = int(window.get("server_errors") or 0)
    rate = error_rate_pct(errors, total)
    return {
        **window,
        "error_rate_pct": rate,
        "error_rate_target_pct": ERROR_RATE_TARGET_PCT,
        "within_target": None if rate is None else rate < ERROR_RATE_TARGET_PCT,
    }


def combined_request_metrics(
    process: dict[str, Any],
    persisted_24h: Optional[dict[str, Any]],
    persisted_7d: Optional[dict[str, Any]],
) -> dict[str, Any]:
    """Headline error rate: persisted buckets first, counters as fallback.

    Persisted hourly buckets are platform-wide and survive restarts, so
    they win whenever they hold requests. Per-worker counters (reset on
    restart) are used only when the buckets are empty or unreadable,
    and the ``source``/``scope`` fields say which figure is shown. With
    nothing observed anywhere the rate is ``None`` — "no data yet",
    never a fabricated 0%.
    """
    persisted: dict[str, Any] = {
        "available": persisted_24h is not None,
        "scope": PERSISTED_SCOPE,
        "last_24h": _window_rate(persisted_24h) if persisted_24h else None,
        "last_7d": _window_rate(persisted_7d) if persisted_7d else None,
        "note": (
            "Trailing hourly buckets: the current partial UTC hour plus "
            "the previous buckets in the window."
            if persisted_24h is not None
            else "Persisted hourly buckets could not be read (migration "
            "0091 may not be applied yet); showing per-worker counters."
        ),
    }
    headline_24h = persisted["last_24h"]
    if headline_24h and headline_24h["total_requests"] > 0:
        return {
            "source": "persisted_hourly_buckets",
            "scope": PERSISTED_SCOPE,
            "requests_observed": headline_24h["total_requests"],
            "by_status_class": process["by_status_class"],
            "server_errors_observed": headline_24h["server_errors"],
            "error_rate_pct": headline_24h["error_rate_pct"],
            "error_rate_target_pct": ERROR_RATE_TARGET_PCT,
            "within_target": headline_24h["within_target"],
            "avg_duration_ms": process["avg_duration_ms"],
            "persisted": persisted,
            "process": process,
        }
    if process["requests_observed"] > 0 or persisted_24h is None:
        return {
            **process,
            "source": "process_counters",
            "persisted": persisted,
            "process": process,
        }
    # Buckets readable but empty and this worker has seen nothing:
    # honest no-data against the persisted scope.
    return {
        "source": "persisted_hourly_buckets",
        "scope": PERSISTED_SCOPE,
        "requests_observed": 0,
        "by_status_class": process["by_status_class"],
        "server_errors_observed": 0,
        "error_rate_pct": None,
        "error_rate_target_pct": ERROR_RATE_TARGET_PCT,
        "within_target": None,
        "avg_duration_ms": process["avg_duration_ms"],
        "persisted": persisted,
        "process": process,
    }


def backup_status(
    backup_dir: Optional[str], *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Report backup visibility from ``ORAONE_BACKUP_DIR`` without leaking it.

    The backup script (``scripts/backup.sh``) writes outside the live copy
    and usually outside this process's mount namespace, so "not visible"
    is an honest, expected state — it is reported, not hidden. Only counts
    and ages are returned; the path and passphrase location never leave
    the server.
    """
    if not backup_dir:
        return {
            "status": "not_configured",
            "note": "ORAONE_BACKUP_DIR is not set for this process; backup "
            "state cannot be verified from the console. See "
            "docs/operations/BACKUP-RESTORE.md.",
            "backup_count": None,
            "latest_backup_at": None,
            "latest_age_hours": None,
        }
    try:
        entries = [
            p
            for p in Path(backup_dir).iterdir()
            if p.is_file() and p.name.startswith("oraone-backup")
        ]
    except OSError:
        return {
            "status": "not_visible",
            "note": "A backup directory is configured but is not readable "
            "from this process (expected when backups live outside the "
            "app container). Verify on the host per "
            "docs/operations/BACKUP-RESTORE.md.",
            "backup_count": None,
            "latest_backup_at": None,
            "latest_age_hours": None,
        }
    if not entries:
        return {
            "status": "none_found",
            "note": "The configured backup directory is readable but holds "
            "no oraone-backup files yet.",
            "backup_count": 0,
            "latest_backup_at": None,
            "latest_age_hours": None,
        }
    latest_mtime = max(p.stat().st_mtime for p in entries)
    latest = datetime.fromtimestamp(latest_mtime, tz=timezone.utc)
    reference = now or _now()
    return {
        "status": "present",
        "note": "Counts and age only; restore proof is the host-side "
        "restore drill in docs/operations/BACKUP-RESTORE.md.",
        "backup_count": len(entries),
        "latest_backup_at": latest.isoformat(),
        "latest_age_hours": round((reference - latest).total_seconds() / 3600, 2),
    }


async def backup_console_status(
    session: AsyncSession,
    backup_dir: Optional[str],
    *,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Console backup section: host-recorded runs first, directory second.

    The recorded runs (``backup_status_records``) are the primary
    signal because backups usually live outside this process. When a
    record exists the headline ``status`` reflects it (ok / stale /
    failed); with no record the directory-visibility status stands and
    ``record_status`` says ``never_recorded`` — unknown, never success.
    """
    visibility = backup_status(backup_dir, now=now)
    summary = await backup_record_summary(session, now=now)
    merged = {**visibility, **summary}
    if summary["record_status"] in ("ok", "stale", "failed"):
        merged["status"] = summary["record_status"]
        merged["note"] = (
            "Status from backup runs recorded by the host; directory "
            "visibility from this process is reported alongside. "
            "Restore proof is the recorded restore drill; procedure in "
            "docs/operations/BACKUP-RESTORE.md."
        )
    elif summary["record_status"] == "never_recorded":
        merged["note"] = (
            visibility["note"] + " No backup run has been recorded yet, so the last "
            "backup and restore drill are unknown from the console."
        )
    return merged


async def _group_counts(session: AsyncSession, stmt) -> list[dict[str, Any]]:
    try:
        rows = (await session.execute(stmt)).all()
    except Exception as e:  # defensive: one bad table must not 500 the console
        log.warning("console group query failed: %s", type(e).__name__)
        return []
    return [
        {"key": str(r[0]) if r[0] is not None else "unknown", "count": int(r[1] or 0)}
        for r in rows
    ]


def cost_coverage_pct(with_cost: int, ai_replies: int) -> Optional[float]:
    """Share of AI replies carrying a stored cost, or ``None`` with no replies.

    Customer messages and human-written agent replies are not in the
    denominator: no model cost applies to them, so counting them would
    understate coverage forever.
    """
    if ai_replies <= 0:
        return None
    return round((with_cost / ai_replies) * 100, 1)


async def _ai_usage(session: AsyncSession, since: datetime) -> dict[str, Any]:
    tokens = await _count(
        session,
        select(func.coalesce(func.sum(Message.token_count), 0)).where(
            Message.created_at >= since
        ),
    )
    messages = await _count(
        session, select(func.count(Message.id)).where(Message.created_at >= since)
    )
    # AI replies are the cost denominator: agent rows a person did not write.
    not_human = Message.metadata_["human"].astext.is_distinct_from("true")
    ai_reply = (Message.sender == MessageSender.agent) & not_human
    ai_replies = await _count(
        session,
        select(func.count(Message.id)).where(Message.created_at >= since, ai_reply),
    )
    # Stored per-message provider cost (USD) lives in message metadata as
    # ``cost_usd``; every current reply path writes it or an explicit
    # ``cost_status`` marker (no model call / usage unavailable). Sum only
    # rows that actually carry a numeric value and report coverage against
    # AI replies, so a partial sum is never presented as total spend.
    cost_text = Message.metadata_["cost_usd"].astext
    numeric = cost_text.op("~")(r"^[0-9]+(\.[0-9]+)?$")
    cost_rows = await _count(
        session,
        select(func.count(Message.id)).where(
            Message.created_at >= since, ai_reply, numeric
        ),
    )
    status_rows = await _count(
        session,
        select(func.count(Message.id)).where(
            Message.created_at >= since,
            ai_reply,
            Message.metadata_["cost_status"].astext.is_not(None),
        ),
    )
    stored_cost: Optional[float] = None
    if cost_rows:
        try:
            value = await session.scalar(
                select(func.coalesce(func.sum(cast(cost_text, Float)), 0.0)).where(
                    Message.created_at >= since, ai_reply, numeric
                )
            )
            stored_cost = round(float(value or 0.0), 6)
        except Exception as e:
            log.warning("console ai cost query failed: %s", type(e).__name__)
    coverage = cost_coverage_pct(cost_rows, ai_replies)
    # Auxiliary calls (titles, follow-up suggestions, classification,
    # embeddings, workflow steps, simulations) settle against the same
    # usage counters but produce no reply row; since migration 0102
    # each settled call records its purpose and catalogue cost, so
    # this window can show that spend beside reply cost instead of
    # leaving the reply sum as an unexplained floor. Calls settled
    # before recording existed are not backfilled. An unreadable store
    # reports unavailable (None), never a fabricated zero.
    auxiliary_calls: Optional[int] = None
    auxiliary_cost_usd: Optional[float] = None
    auxiliary_by_purpose: list[dict[str, Any]] = []
    try:
        aux_rows = (
            await session.execute(
                select(
                    AiAuxiliaryCall.purpose,
                    func.count(AiAuxiliaryCall.id),
                    func.coalesce(func.sum(AiAuxiliaryCall.cost_micro_usd), 0),
                )
                .where(AiAuxiliaryCall.created_at >= since)
                .group_by(AiAuxiliaryCall.purpose)
                .order_by(func.sum(AiAuxiliaryCall.cost_micro_usd).desc())
            )
        ).all()
        auxiliary_calls = sum(int(r[1] or 0) for r in aux_rows)
        auxiliary_cost_usd = round(sum(int(r[2] or 0) for r in aux_rows) / 1_000_000, 6)
        auxiliary_by_purpose = [
            {
                "purpose": str(r[0]),
                "calls": int(r[1] or 0),
                "cost_usd": round(int(r[2] or 0) / 1_000_000, 6),
            }
            for r in aux_rows
        ]
    except Exception as e:
        log.warning("console auxiliary ai cost query failed: %s", type(e).__name__)
    total_recorded_cost_usd: Optional[float] = None
    if stored_cost is not None and auxiliary_cost_usd is not None:
        total_recorded_cost_usd = round(stored_cost + auxiliary_cost_usd, 6)
    if ai_replies and cost_rows >= ai_replies:
        note = (
            "Every AI reply in this window carries a stored cost_usd "
            "(replies no model produced are stored as 0). Auxiliary "
            "calls such as titles, follow-up suggestions and embeddings "
            "are recorded separately by purpose and added into the "
            "total recorded cost; auxiliary calls settled before "
            "recording began are not backfilled, so older windows "
            "remain a floor and provider invoices remain the source "
            "of truth for total spend."
        )
    else:
        note = (
            "Sum of per-message cost_usd values actually stored plus "
            "recorded auxiliary call cost; AI replies without stored "
            "cost (older rows, or a model that reported no token "
            "split) and auxiliary calls settled before recording "
            "began are excluded, so this is a floor, not total "
            "provider spend. Provider invoices remain the source of "
            "truth."
        )
    return {
        "messages": messages,
        "ai_replies": ai_replies,
        "tokens": int(tokens),
        "stored_cost_usd": stored_cost,
        "messages_with_stored_cost": cost_rows,
        "messages_with_cost_status": status_rows,
        "messages_without_stored_cost": max(0, ai_replies - cost_rows),
        "cost_coverage_pct": coverage,
        "auxiliary_calls": auxiliary_calls,
        "auxiliary_cost_usd": auxiliary_cost_usd,
        "auxiliary_by_purpose": auxiliary_by_purpose,
        "total_recorded_cost_usd": total_recorded_cost_usd,
        "cost_note": note,
    }


async def console_health(session: AsyncSession) -> dict[str, Any]:
    """The 20-section console snapshot (health/errors/AI/automation/etc.)."""
    now = _now()
    h1, h24, d7, d30 = (
        now - timedelta(hours=1),
        now - timedelta(hours=24),
        now - timedelta(days=7),
        now - timedelta(days=30),
    )

    # Database probe with real latency.
    db_ok, db_latency_ms = True, None
    try:
        started = time.perf_counter()
        await session.execute(text("SELECT 1"))
        db_latency_ms = round((time.perf_counter() - started) * 1000, 2)
    except Exception:
        db_ok = False

    from app.services import metrics
    from app.services.request_buckets import flush_pending, persisted_totals

    # Flush this worker's pending bucket counts so the persisted
    # figure includes its latest requests. Fail-open: a failed flush
    # leaves the counts pending and the read below still runs.
    await flush_pending()
    persisted_24h = await persisted_totals(session, now=now, hours=24)
    persisted_7d = await persisted_totals(session, now=now, hours=24 * 7)

    errors = {
        "last_1h": await _count(
            session,
            select(func.count(ErrorEvent.id)).where(ErrorEvent.occurred_at >= h1),
        ),
        "last_24h": await _count(
            session,
            select(func.count(ErrorEvent.id)).where(ErrorEvent.occurred_at >= h24),
        ),
        "last_7d": await _count(
            session,
            select(func.count(ErrorEvent.id)).where(ErrorEvent.occurred_at >= d7),
        ),
        "top_routes_24h": await _group_counts(
            session,
            select(ErrorEvent.route, func.count(ErrorEvent.id))
            .where(ErrorEvent.occurred_at >= h24)
            .group_by(ErrorEvent.route)
            .order_by(func.count(ErrorEvent.id).desc())
            .limit(10),
        ),
        "source": "error_events (scrubbed 5xx records); full detail on "
        "the Errors and Logs pages",
    }

    # Background-worker liveness from its recorded heartbeats: alive
    # only while a heartbeat is recent, stale/never_seen otherwise.
    worker = await worker_status_summary(session, now=now)

    return {
        "generated_at": now.isoformat(),
        "health": {
            "database": {
                "status": "operational" if db_ok else "down",
                "latency_ms": db_latency_ms,
            },
            "worker": worker,
            "host": _host_metrics(),
        },
        "requests": combined_request_metrics(
            process_request_metrics(metrics.snapshot()), persisted_24h, persisted_7d
        ),
        "errors": errors,
        "ai": {
            "last_24h": await _ai_usage(session, h24),
            "last_7d": await _ai_usage(session, d7),
            "last_30d": await _ai_usage(session, d30),
        },
        "automation": {
            "workflows_by_status": await _group_counts(
                session,
                select(cast(Workflow.status, String), func.count(Workflow.id))
                .where(Workflow.deleted_at.is_(None))
                .group_by(cast(Workflow.status, String)),
            ),
            "runs_24h_by_status": await _group_counts(
                session,
                select(cast(WorkflowRun.status, String), func.count(WorkflowRun.id))
                .where(WorkflowRun.created_at >= h24)
                .group_by(cast(WorkflowRun.status, String)),
            ),
            "runs_7d": await _count(
                session,
                select(func.count(WorkflowRun.id)).where(WorkflowRun.created_at >= d7),
            ),
            # The scheduler/outbox run in the background worker; its
            # heartbeat state belongs beside the run counts.
            "worker": worker,
        },
        "security": {
            "events_24h": await _count(
                session,
                select(func.count(SecurityEvent.id)).where(
                    SecurityEvent.created_at >= h24
                ),
            ),
            "events_7d_by_severity": await _group_counts(
                session,
                select(
                    cast(SecurityEvent.severity, String),
                    func.count(SecurityEvent.id),
                )
                .where(SecurityEvent.created_at >= d7)
                .group_by(cast(SecurityEvent.severity, String)),
            ),
        },
        "support": {
            "submissions_7d_by_type": await _group_counts(
                session,
                select(ContactSubmission.type, func.count(ContactSubmission.id))
                .where(ContactSubmission.created_at >= d7)
                .group_by(ContactSubmission.type),
            ),
            "tickets_by_status": await _group_counts(
                session,
                select(
                    ContactSubmission.ticket_status,
                    func.count(ContactSubmission.id),
                ).group_by(ContactSubmission.ticket_status),
            ),
            "note": "Support submissions carry a ticket status "
            "(new/in_progress/resolved), platform-admin assignment and "
            "SLA tracking (start within 24 hours, resolution within 72 "
            "hours of receipt); reply drafts can be recorded in the "
            "console but are not sent — sending happens from the team "
            "mailbox until a support sender identity is decided.",
        },
        "billing": {
            "invoices_by_status": await _group_counts(
                session,
                select(cast(Invoice.status, String), func.count(Invoice.id)).group_by(
                    cast(Invoice.status, String)
                ),
            ),
            "note": "Free beta: billing is off and no payment is collected. "
            "Invoice rows, if any, are access records only.",
        },
        "backup": await backup_console_status(
            session, os.environ.get("ORAONE_BACKUP_DIR"), now=now
        ),
    }
