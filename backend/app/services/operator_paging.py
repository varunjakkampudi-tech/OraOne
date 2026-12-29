"""Operator paging for operational alerts: one generic HTTPS webhook.

When an alert evaluation moves a condition to firing, escalates its
severity, keeps it firing past the cooldown, or resolves it after it
was paged, this module POSTs one small JSON payload to the webhook in
``ORAONE_OPERATOR_ALERT_WEBHOOK_URL`` and records the outcome on the
alert row (``last_page_*`` columns, migration ``0096``). The receiver
is operator-chosen (chat/paging/incident tooling); this module knows
nothing about any provider and sends no provider-specific shape.

Fail-closed and honest states:

- Unset URL: nothing is sent and the attempt is recorded as
  ``not_configured``. A firing alert row never implies a page; only
  ``last_page_status = 'sent'`` means a receiver accepted one.
- The URL is configuration that may carry a secret in its path: it is
  never logged, stored, or included in a payload or error record.
- Production-like environments require ``https`` (also enforced at
  startup); a plain-``http`` URL is refused at send time and recorded
  as failed. Development may use ``http`` to a loopback receiver
  only. Every non-loopback destination goes through the pinned egress
  guard (public addresses only, no redirects), so a webhook URL
  cannot be used to reach internal services.
- One attempt per page, no in-process retry: a failed delivery is
  recorded and the next evaluation after the cooldown re-pages a
  still-firing alert, which bounds retries to the evaluation cadence
  instead of storming a struggling receiver.
- Cooldown/dedupe: a still-firing alert re-pages at most once per
  ``ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS`` (default one hour) as a
  reminder; severity escalation bypasses the cooldown. The claim
  (``last_page_status = 'pending'``) is committed before the HTTP
  call, so a concurrent evaluation sees the recent claim and does not
  double-page; a sender that dies mid-send leaves ``pending``, which
  the cooldown treats as an attempt, never as delivered.
- The payload carries the alert kind, severity, status, occurrence
  count, allowlisted numeric measurements and timestamps only — no
  summary text, details blob, hostnames, event ids, tenant data or
  credentials.

Transaction ownership differs from the evaluators: the caller commits
the evaluation first, then this module owns its commits (claim before
sending, outcome after), so a page is never sent for alert state that
rolled back and the network call never holds a database transaction
open. Callers must run under the RLS service context
(``operational_alerts`` is service-only).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import is_production_environment
from app.database.models.operations import (
    OperationalAlert,
    OperationalAlertPageEvent,
    OperationalAlertPageStatus,
    OperationalAlertStatus,
)
from app.services.egress_guard import (
    UnsafeDestinationError,
    pinned_request_capped,
    resolve_public_target,
)

log = logging.getLogger("app.operator_paging")

WEBHOOK_URL_ENV = "ORAONE_OPERATOR_ALERT_WEBHOOK_URL"
COOLDOWN_ENV = "ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS"

#: Minimum gap between pages for one still-firing alert. An hour
#: keeps a known incident visible without training the operator to
#: ignore the channel; escalation and resolution always send.
DEFAULT_COOLDOWN_SECONDS = 60 * 60
MIN_COOLDOWN_SECONDS = 60
MAX_COOLDOWN_SECONDS = 24 * 60 * 60

#: One attempt, short timeout: paging must never stall evaluation.
SEND_TIMEOUT_SECONDS = 5.0
#: Only the status code is used; never buffer a receiver's whole body.
MAX_RESPONSE_BYTES = 64 * 1024

_SEVERITY_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}

#: Numeric measurements copied from alert details into the payload.
#: Everything else in details (hostnames, pids, event ids, worker
#: rows) stays in the console and never leaves the server.
_PAYLOAD_COUNT_KEYS = (
    "total_requests",
    "server_errors",
    "error_rate_pct",
    "target_pct",
    "min_requests",
    "latency_sample_count",
    "avg_latency_ms",
    "max_latency_ms",
    "threshold_ms",
    "min_samples",
    "window_buckets",
    "aged_count",
    "oldest_age_hours",
    "threshold_hours",
    "alive_count",
    "stale_count",
    "last_seen_age_seconds",
    "stale_after_seconds",
)

#: A sender takes (url, body, headers) and returns the HTTP status.
#: Tests inject one; the default is :func:`_send_webhook`.
Sender = Callable[[str, bytes, dict[str, str]], Awaitable[int]]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def webhook_url_from_env(env: Optional[Mapping[str, str]] = None) -> str:
    """Configured operator webhook URL; empty means paging is off."""
    source = os.environ if env is None else env
    return (source.get("ORAONE_OPERATOR_ALERT_WEBHOOK_URL") or "").strip()


def cooldown_seconds_from_env(env: Optional[Mapping[str, str]] = None) -> int:
    """Reminder cooldown, clamped; invalid values use the default."""
    source = os.environ if env is None else env
    raw = (source.get("ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS") or "").strip()
    if not raw:
        return DEFAULT_COOLDOWN_SECONDS
    try:
        value = int(raw)
    except ValueError:
        log.warning("operator paging cooldown is not a number; using default")
        return DEFAULT_COOLDOWN_SECONDS
    return max(MIN_COOLDOWN_SECONDS, min(MAX_COOLDOWN_SECONDS, value))


@dataclass(frozen=True)
class AlertSnapshot:
    """Alert state before an evaluation, for transition detection."""

    alert_key: str
    status: str
    severity: str


async def snapshot_alerts(
    db: AsyncSession, *, alert_keys: Optional[tuple[str, ...]] = None
) -> dict[str, AlertSnapshot]:
    """Current status/severity per alert key (all keys by default)."""
    stmt = select(OperationalAlert)
    if alert_keys is not None:
        stmt = stmt.where(OperationalAlert.alert_key.in_(alert_keys))
    rows = (await db.scalars(stmt)).all()
    return {
        row.alert_key: AlertSnapshot(
            alert_key=row.alert_key, status=row.status, severity=row.severity
        )
        for row in rows
    }


@dataclass(frozen=True)
class PageOutcome:
    """What paging did for one alert in one pass."""

    alert_key: str
    event: Optional[str]
    status: str  # sent / failed / not_configured / suppressed
    http_status: Optional[int] = None
    error: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "alert_key": self.alert_key,
            "event": self.event,
            "status": self.status,
            "http_status": self.http_status,
            "error": self.error,
        }


def build_payload(
    row: OperationalAlert, *, event: str, now: datetime
) -> dict[str, Any]:
    """Webhook body: kind/severity/counts/timestamps, nothing else."""
    counts: dict[str, Any] = {}
    details = row.details if isinstance(row.details, dict) else {}
    for key in _PAYLOAD_COUNT_KEYS:
        value = details.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            counts[key] = value
    by_severity = details.get("counts_by_severity")
    if isinstance(by_severity, dict):
        counts["counts_by_severity"] = {
            str(name): count
            for name, count in by_severity.items()
            if isinstance(count, int) and not isinstance(count, bool)
        }
    return {
        "event": f"operational_alert.{event}",
        "alert_key": row.alert_key,
        "kind": row.kind,
        "severity": row.severity,
        "status": row.status,
        "occurrence_count": row.occurrence_count,
        "counts": counts,
        "first_fired_at": row.first_fired_at.isoformat()
        if row.first_fired_at
        else None,
        "last_evaluated_at": row.last_evaluated_at.isoformat()
        if row.last_evaluated_at
        else None,
        "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
        "sent_at": now.isoformat(),
    }


def _is_loopback_host(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")


async def _send_webhook(url: str, body: bytes, headers: dict[str, str]) -> int:
    """POST through the pinned egress guard; return the HTTP status.

    Plain ``http`` reaches a loopback receiver only (development);
    anything else must be ``https`` to a public address. Redirects
    are not followed: a redirect target would bypass validation.
    """
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if scheme == "http" and _is_loopback_host(host):
        async with httpx.AsyncClient(
            timeout=SEND_TIMEOUT_SECONDS, follow_redirects=False
        ) as client:
            resp = await client.post(url, content=body, headers=headers)
        return resp.status_code
    if scheme != "https":
        raise UnsafeDestinationError("scheme", "webhook URL must use https")
    target = await asyncio.to_thread(resolve_public_target, url)
    async with httpx.AsyncClient(
        timeout=SEND_TIMEOUT_SECONDS, follow_redirects=False
    ) as client:
        pinned = await pinned_request_capped(
            client,
            "POST",
            target,
            max_bytes=MAX_RESPONSE_BYTES,
            content=body,
            headers=headers,
        )
    return pinned.status_code


def _candidate_event(
    row: OperationalAlert,
    before: Optional[AlertSnapshot],
    *,
    now: datetime,
    cooldown_seconds: int,
) -> Optional[str]:
    """Page event this row warrants now, or None to stay silent."""
    if row.status == OperationalAlertStatus.FIRING:
        if before is None or before.status != OperationalAlertStatus.FIRING:
            return OperationalAlertPageEvent.FIRING
        if _SEVERITY_RANK.get(row.severity, 0) > _SEVERITY_RANK.get(before.severity, 0):
            return OperationalAlertPageEvent.ESCALATED
        if (
            row.last_page_status
            in (
                None,
                OperationalAlertPageStatus.NOT_CONFIGURED,
            )
            or row.last_paged_at is None
        ):
            # Never actually paged (no webhook was configured when it
            # fired, or paging predates this row): page on the first
            # evaluation that can, instead of waiting out a cooldown
            # for a page nobody received.
            return OperationalAlertPageEvent.FIRING
        if row.last_paged_at is not None:
            age = (now - row.last_paged_at).total_seconds()
            if age >= cooldown_seconds:
                return OperationalAlertPageEvent.REMINDER
        return None
    if row.status == OperationalAlertStatus.RESOLVED:
        transitioned = (
            before is not None and before.status == OperationalAlertStatus.FIRING
        )
        # Also recover a resolution whose page never ran (process died
        # between the evaluation commit and paging): the row resolved
        # but the last page still announced it firing.
        unannounced = row.last_page_event in (
            OperationalAlertPageEvent.FIRING,
            OperationalAlertPageEvent.ESCALATED,
            OperationalAlertPageEvent.REMINDER,
        ) and row.last_page_status in (
            OperationalAlertPageStatus.SENT,
            OperationalAlertPageStatus.FAILED,
            OperationalAlertPageStatus.PENDING,
        )
        if transitioned or unannounced:
            return OperationalAlertPageEvent.RESOLVED
    return None


async def _record(
    db: AsyncSession,
    row: OperationalAlert,
    *,
    event: str,
    status: str,
    now: datetime,
    http_status: Optional[int] = None,
    error: Optional[str] = None,
    count_attempt: bool = False,
) -> None:
    row.last_paged_at = now
    row.last_page_status = status
    row.last_page_event = event
    row.last_paged_severity = row.severity
    row.last_page_http_status = http_status
    row.last_page_error = error[:255] if error else None
    if count_attempt:
        row.page_count = (row.page_count or 0) + 1
    await db.commit()


async def page_alert_transitions(
    db: AsyncSession,
    *,
    before: Mapping[str, AlertSnapshot],
    alert_keys: Optional[tuple[str, ...]] = None,
    now: Optional[datetime] = None,
    webhook_url: Optional[str] = None,
    cooldown_seconds: Optional[int] = None,
    sender: Optional[Sender] = None,
    environment: Optional[str] = None,
) -> list[PageOutcome]:
    """Page every alert that transitioned since ``before`` was taken.

    The caller must have committed the evaluation already; this
    function commits its own claim/outcome records. It never raises
    for a delivery problem: failures are recorded on the row and
    returned as outcomes, so evaluation results stand even when the
    receiver is down.
    """
    reference = now or _now()
    url = webhook_url_from_env() if webhook_url is None else webhook_url.strip()
    cooldown = (
        cooldown_seconds_from_env() if cooldown_seconds is None else cooldown_seconds
    )
    send = sender or _send_webhook
    production = is_production_environment(
        os.environ.get("ENVIRONMENT") if environment is None else environment
    )

    stmt = select(OperationalAlert).order_by(OperationalAlert.alert_key)
    if alert_keys is not None:
        stmt = stmt.where(OperationalAlert.alert_key.in_(alert_keys))
    rows = list((await db.scalars(stmt)).all())

    outcomes: list[PageOutcome] = []
    for row in rows:
        event = _candidate_event(
            row, before.get(row.alert_key), now=reference, cooldown_seconds=cooldown
        )
        if event is None:
            if row.status == OperationalAlertStatus.FIRING:
                outcomes.append(
                    PageOutcome(
                        alert_key=row.alert_key, event=None, status="suppressed"
                    )
                )
            continue
        if (
            event == OperationalAlertPageEvent.RESOLVED
            and url
            and (row.page_count or 0) == 0
        ):
            # Configured now, but this episode was never paged (for
            # example it fired and resolved between evaluations):
            # a resolved page with no firing page only confuses.
            outcomes.append(
                PageOutcome(alert_key=row.alert_key, event=event, status="suppressed")
            )
            continue
        if not url:
            already_recorded = (
                row.last_page_status == OperationalAlertPageStatus.NOT_CONFIGURED
                and row.last_page_event == event
                and row.last_paged_severity == row.severity
            )
            if not already_recorded:
                await _record(
                    db,
                    row,
                    event=event,
                    status=OperationalAlertPageStatus.NOT_CONFIGURED,
                    now=reference,
                )
            outcomes.append(
                PageOutcome(
                    alert_key=row.alert_key, event=event, status="not_configured"
                )
            )
            continue
        if production and not url.lower().startswith("https://"):
            await _record(
                db,
                row,
                event=event,
                status=OperationalAlertPageStatus.FAILED,
                now=reference,
                error="webhook URL must use https in production",
                count_attempt=True,
            )
            outcomes.append(
                PageOutcome(
                    alert_key=row.alert_key,
                    event=event,
                    status="failed",
                    error="webhook URL must use https in production",
                )
            )
            continue
        # Claim first, committed, so a concurrent evaluation sees the
        # attempt and the cooldown suppresses a duplicate page.
        await _record(
            db,
            row,
            event=event,
            status=OperationalAlertPageStatus.PENDING,
            now=reference,
        )
        body = json.dumps(
            build_payload(row, event=event, now=reference),
            separators=(",", ":"),
        ).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "OraOne-Operator-Alerts/1.0",
            "X-OraOne-Event": f"operational_alert.{event}",
        }
        http_status: Optional[int] = None
        error: Optional[str] = None
        try:
            http_status = await send(url, body, headers)
            if not 200 <= http_status < 300:
                error = f"receiver returned HTTP {http_status}"
        except UnsafeDestinationError as exc:
            error = f"destination rejected: {exc.reason}"
        except Exception as exc:  # noqa: BLE001 - record, never raise into evaluation
            # Exception type only: text can carry the URL (a secret).
            error = f"delivery failed: {type(exc).__name__}"
        status = (
            OperationalAlertPageStatus.SENT
            if error is None
            else OperationalAlertPageStatus.FAILED
        )
        await _record(
            db,
            row,
            event=event,
            status=status,
            now=reference,
            http_status=http_status,
            error=error,
            count_attempt=True,
        )
        if error is None:
            log.info(
                "operator page sent alert=%s event=%s http=%s",
                row.alert_key,
                event,
                http_status,
            )
        else:
            log.warning(
                "operator page failed alert=%s event=%s error=%s",
                row.alert_key,
                event,
                error,
            )
        outcomes.append(
            PageOutcome(
                alert_key=row.alert_key,
                event=event,
                status=status,
                http_status=http_status,
                error=error,
            )
        )
    return outcomes
