"""Operator paging + scheduled alert evaluation.

Covers the webhook delivery contract (unset URL is a recorded no-op,
firing sends once, cooldown dedupes repeat evaluations, escalation
bypasses the cooldown, a still-firing alert re-pages as a reminder
after it, resolution notifies only after a firing page, receiver
failures are recorded and never raise, the payload carries
kind/severity/counts/timestamps only, plain http is refused in
production), the scheduled evaluate-all pass with its single-runner
advisory lock, configuration validation, and migration 0096's shape.
No live PostgreSQL or network: fake sessions and injected senders in
the same contract style as the operational-alerts suites.
"""

from __future__ import annotations

import importlib.util
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from app.core.startup_checks import find_configuration_problems
from app.database.models.operations import (
    OperationalAlert,
    OperationalAlertKind,
    OperationalAlertStatus,
    WorkerHeartbeat,
)
from app.services.alert_evaluation import (
    evaluate_all_alerts,
    interval_seconds_from_env,
    run_scheduled_evaluation,
)
from app.services.operator_paging import (
    AlertSnapshot,
    build_payload,
    cooldown_seconds_from_env,
    page_alert_transitions,
    snapshot_alerts,
    webhook_url_from_env,
)

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 29, 6, 37, tzinfo=timezone.utc)
WEBHOOK = "https://hooks.acme-tools.dev/services/secret-token-value"


class _FakeSession:
    """In-memory session: alerts, heartbeats, security events, totals.

    ``scalars`` dispatches on the selected table like the
    stale-signal suite; ``scalar``/``execute`` also serve the
    advisory-lock statements when ``dialect`` is postgresql.
    """

    def __init__(
        self,
        alerts=(),
        *,
        heartbeats=(),
        events=(),
        totals_row=None,
        dialect="sqlite",
        lock_acquired=True,
    ):
        self.alerts = {row.alert_key: row for row in alerts}
        self.heartbeats = list(heartbeats)
        self.events = list(events)
        self.totals_row = totals_row
        self.dialect = dialect
        self.lock_acquired = lock_acquired
        self.lock_statements: list[str] = []
        self.info: dict = {}
        self.commits = 0
        self.flushes = 0
        self.rollbacks = 0
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name=dialect))

    async def scalar(self, stmt, params=None):
        if "pg_try_advisory_lock" in str(stmt):
            self.lock_statements.append("lock")
            return self.lock_acquired
        values = list(stmt.compile().params.values())
        for key, row in self.alerts.items():
            if key in values:
                return row
        return None

    async def scalars(self, stmt):
        sql = str(stmt)
        values = []
        for value in stmt.compile().params.values():
            if isinstance(value, (list, tuple)):
                values.extend(value)
            else:
                values.append(value)
        if "worker_heartbeats" in sql:
            rows = sorted(self.heartbeats, key=lambda r: r.last_seen_at, reverse=True)
            return SimpleNamespace(all=lambda: rows)
        if "security_events" in sql:
            cutoff = next(v for v in values if isinstance(v, datetime))
            rows = [
                event
                for event in self.events
                if event.status in values
                and event.severity in values
                and event.created_at < cutoff
            ]
            rows.sort(key=lambda e: e.created_at)
            return SimpleNamespace(all=lambda: rows)
        if "operational_alerts" in sql:
            rows = sorted(self.alerts.values(), key=lambda r: r.alert_key)
            keys = [v for v in values if isinstance(v, str)]
            if keys:
                rows = [r for r in rows if r.alert_key in keys]
            return SimpleNamespace(all=lambda: rows)
        raise AssertionError(f"unexpected scalars select: {sql}")

    def add(self, row):
        if row.id is None:
            row.id = uuid.uuid4()
        self.alerts[row.alert_key] = row

    async def flush(self):
        self.flushes += 1

    async def execute(self, stmt, params=None):
        if "pg_advisory_unlock" in str(stmt):
            self.lock_statements.append("unlock")
            return SimpleNamespace()
        row = self.totals_row
        return SimpleNamespace(one=lambda: row)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _alert(
    *,
    key=OperationalAlertKind.ERROR_RATE_BREACH,
    severity="high",
    status=OperationalAlertStatus.FIRING,
    details=None,
    **paging,
):
    row = OperationalAlert(
        id=uuid.uuid4(),
        alert_key=key,
        kind=key,
        severity=severity,
        status=status,
        summary="Server error rate 2.0% is above the 0.5% target.",
        details=details
        if details is not None
        else {"total_requests": 1000, "server_errors": 20, "error_rate_pct": 2.0},
        first_fired_at=NOW,
        last_evaluated_at=NOW,
        resolved_at=NOW if status == OperationalAlertStatus.RESOLVED else None,
        occurrence_count=1,
        page_count=0,
    )
    for name, value in paging.items():
        setattr(row, name, value)
    return row


class _Sender:
    """Injected webhook sender recording every call."""

    def __init__(self, status=200, error=None):
        self.status = status
        self.error = error
        self.calls: list[tuple[str, bytes, dict]] = []

    async def __call__(self, url, body, headers):
        self.calls.append((url, body, headers))
        if self.error is not None:
            raise self.error
        return self.status


async def _page(session, before, sender, **kwargs):
    kwargs.setdefault("now", NOW)
    kwargs.setdefault("webhook_url", WEBHOOK)
    kwargs.setdefault("environment", "production")
    return await page_alert_transitions(session, before=before, sender=sender, **kwargs)


# --------------------------------------------------------------------------- #
# Delivery contract
# --------------------------------------------------------------------------- #


async def test_unset_webhook_is_a_recorded_no_op():
    row = _alert()
    session = _FakeSession([row])
    sender = _Sender()
    outcomes = await _page(session, {}, sender, webhook_url="")
    assert [o.status for o in outcomes] == ["not_configured"]
    assert sender.calls == []
    assert row.last_page_status == "not_configured"
    assert row.last_page_event == "firing"
    assert row.page_count == 0
    # A repeat evaluation while still unset does not rewrite the record.
    before = {row.alert_key: AlertSnapshot(row.alert_key, "firing", "high")}
    commits = session.commits
    outcomes = await _page(
        session, before, sender, webhook_url="", now=NOW + timedelta(minutes=5)
    )
    assert [o.status for o in outcomes] == ["not_configured"]
    assert session.commits == commits
    assert sender.calls == []


async def test_firing_sends_once_and_records_delivery():
    row = _alert()
    session = _FakeSession([row])
    sender = _Sender(status=204)
    outcomes = await _page(session, {}, sender)
    assert [(o.event, o.status, o.http_status) for o in outcomes] == [
        ("firing", "sent", 204)
    ]
    assert len(sender.calls) == 1
    url, body, headers = sender.calls[0]
    assert url == WEBHOOK
    assert headers["X-OraOne-Event"] == "operational_alert.firing"
    payload = json.loads(body)
    assert payload["kind"] == "error_rate_breach"
    assert payload["severity"] == "high"
    assert payload["counts"]["server_errors"] == 20
    assert row.last_page_status == "sent"
    assert row.last_page_http_status == 204
    assert row.page_count == 1
    # Claim committed before the send, outcome after it.
    assert session.commits == 2


async def test_cooldown_dedupes_then_reminds():
    row = _alert()
    session = _FakeSession([row])
    sender = _Sender()
    await _page(session, {}, sender)
    before = {row.alert_key: AlertSnapshot(row.alert_key, "firing", "high")}
    outcomes = await _page(session, before, sender, now=NOW + timedelta(minutes=30))
    assert [o.status for o in outcomes] == ["suppressed"]
    assert len(sender.calls) == 1
    outcomes = await _page(
        session, before, sender, now=NOW + timedelta(hours=1, minutes=1)
    )
    assert [(o.event, o.status) for o in outcomes] == [("reminder", "sent")]
    assert len(sender.calls) == 2
    assert row.page_count == 2


async def test_escalation_bypasses_cooldown():
    row = _alert(key=OperationalAlertKind.SECURITY_UNACKNOWLEDGED, severity="critical")
    session = _FakeSession([row])
    sender = _Sender()
    before = {row.alert_key: AlertSnapshot(row.alert_key, "firing", "high")}
    row.last_page_status = "sent"
    row.last_page_event = "firing"
    row.last_paged_at = NOW
    row.page_count = 1
    outcomes = await _page(session, before, sender, now=NOW + timedelta(minutes=5))
    assert [(o.event, o.status) for o in outcomes] == [("escalated", "sent")]
    assert len(sender.calls) == 1


async def test_resolve_notifies_after_a_firing_page():
    row = _alert()
    session = _FakeSession([row])
    sender = _Sender()
    await _page(session, {}, sender)
    before = {row.alert_key: AlertSnapshot(row.alert_key, "firing", "high")}
    row.status = OperationalAlertStatus.RESOLVED
    row.resolved_at = NOW + timedelta(minutes=10)
    outcomes = await _page(session, before, sender, now=NOW + timedelta(minutes=10))
    assert [(o.event, o.status) for o in outcomes] == [("resolved", "sent")]
    payload = json.loads(sender.calls[-1][1])
    assert payload["event"] == "operational_alert.resolved"
    assert payload["status"] == "resolved"
    assert row.last_page_event == "resolved"


async def test_resolve_without_a_firing_page_is_suppressed():
    row = _alert(status=OperationalAlertStatus.RESOLVED)
    session = _FakeSession([row])
    sender = _Sender()
    before = {row.alert_key: AlertSnapshot(row.alert_key, "firing", "high")}
    outcomes = await _page(session, before, sender)
    assert [o.status for o in outcomes] == ["suppressed"]
    assert sender.calls == []


async def test_receiver_failure_is_recorded_not_raised():
    row = _alert()
    session = _FakeSession([row])
    sender = _Sender(status=500)
    outcomes = await _page(session, {}, sender)
    assert [(o.status, o.http_status) for o in outcomes] == [("failed", 500)]
    assert row.last_page_status == "failed"
    assert row.last_page_error == "receiver returned HTTP 500"
    assert row.page_count == 1


async def test_transport_failure_records_type_only_never_the_url():
    row = _alert()
    session = _FakeSession([row])
    sender = _Sender(error=ConnectionError(f"cannot reach {WEBHOOK}"))
    outcomes = await _page(session, {}, sender)
    assert [o.status for o in outcomes] == ["failed"]
    assert row.last_page_error == "delivery failed: ConnectionError"
    assert "secret-token-value" not in (row.last_page_error or "")


async def test_plain_http_is_refused_in_production():
    row = _alert()
    session = _FakeSession([row])
    sender = _Sender()
    outcomes = await _page(
        session, {}, sender, webhook_url="http://hooks.example.test/alerts"
    )
    assert [o.status for o in outcomes] == ["failed"]
    assert sender.calls == []
    assert "https" in (row.last_page_error or "")


def test_payload_carries_no_pii_or_internal_details():
    row = _alert(
        key=OperationalAlertKind.WORKER_STALE,
        details={
            "alive_count": 0,
            "stale_count": 2,
            "last_seen_age_seconds": 600.0,
            "workers": [{"hostname": "internal-host", "pid": 4242}],
            "event_ids": [str(uuid.uuid4())],
        },
    )
    payload = build_payload(row, event="firing", now=NOW)
    text = json.dumps(payload)
    assert "internal-host" not in text
    assert "4242" not in text
    assert "event_ids" not in text
    assert "summary" not in payload
    assert payload["counts"] == {
        "alive_count": 0,
        "stale_count": 2,
        "last_seen_age_seconds": 600.0,
    }


async def test_snapshot_alerts_reads_status_and_severity():
    row = _alert(severity="critical")
    session = _FakeSession([row])
    snapshot = await snapshot_alerts(session)
    assert snapshot[row.alert_key].status == "firing"
    assert snapshot[row.alert_key].severity == "critical"


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #


def test_config_helpers_clamp_and_default():
    assert webhook_url_from_env({}) == ""
    assert (
        webhook_url_from_env({"ORAONE_OPERATOR_ALERT_WEBHOOK_URL": " https://x "})
        == "https://x"
    )
    assert cooldown_seconds_from_env({}) == 3600
    assert (
        cooldown_seconds_from_env({"ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS": "10"})
        == 60
    )
    assert (
        cooldown_seconds_from_env({"ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS": "999999"})
        == 86400
    )
    assert (
        cooldown_seconds_from_env({"ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS": "soon"})
        == 3600
    )
    assert interval_seconds_from_env({}) == 300
    assert (
        interval_seconds_from_env({"ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS": "30"})
        == 60
    )
    assert (
        interval_seconds_from_env({"ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS": "7200"})
        == 3600
    )
    assert (
        interval_seconds_from_env({"ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS": "often"})
        == 300
    )


def _valid_env(**overrides):
    env = {
        "ENVIRONMENT": "production",
        "JWT_SECRET_KEY": "a-real-looking-secret-key-with-32-plus-chars",
        "OPENROUTER_API_KEY": "sk-real-looking-key",
        "RESEND_API_KEY": "re_real_looking_key",
        "RESEND_FROM": "OraOne <auth@oraone.in>",
        "LEGAL_TERMS_VERSION": "2026-12-21",
        "LEGAL_PRIVACY_VERSION": "2026-12-21",
        "LEGAL_MARKETING_VERSION": "2026-12-21",
        "INTEGRATIONS_ENCRYPTION_KEY": ("MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="),
    }
    env.update(overrides)
    return env


def test_startup_checks_validate_paging_configuration():
    assert find_configuration_problems(_valid_env()) == []
    problems = find_configuration_problems(
        _valid_env(ORAONE_OPERATOR_ALERT_WEBHOOK_URL="http://hooks.test/x")
    )
    assert any("ORAONE_OPERATOR_ALERT_WEBHOOK_URL" in p for p in problems)
    assert not any("hooks.test" in p for p in problems)  # value never shown
    problems = find_configuration_problems(
        _valid_env(ORAONE_OPERATOR_ALERT_WEBHOOK_URL="https://example.com/change-me")
    )
    assert any("placeholder" in p for p in problems)
    problems = find_configuration_problems(
        _valid_env(ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS="30")
    )
    assert any("ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS" in p for p in problems)
    problems = find_configuration_problems(
        _valid_env(ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS="soon")
    )
    assert any("ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS" in p for p in problems)
    assert (
        find_configuration_problems(
            _valid_env(
                ORAONE_OPERATOR_ALERT_WEBHOOK_URL=WEBHOOK,
                ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS="300",
                ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS="3600",
            )
        )
        == []
    )


# --------------------------------------------------------------------------- #
# Scheduled evaluation
# --------------------------------------------------------------------------- #


def _fresh_heartbeat(at=NOW):
    return WorkerHeartbeat(
        id=uuid.uuid4(),
        worker_name="background-worker",
        hostname="worker-host",
        pid=4242,
        version="1.0.0",
        started_at=at - timedelta(hours=2),
        last_seen_at=at - timedelta(seconds=5),
        heartbeat_count=7,
    )


async def test_evaluate_all_pages_the_firing_transition(monkeypatch):
    monkeypatch.setenv("ORAONE_OPERATOR_ALERT_WEBHOOK_URL", WEBHOOK)
    monkeypatch.setenv("ENVIRONMENT", "production")
    latest = NOW.replace(minute=0, second=0, microsecond=0)
    session = _FakeSession(
        heartbeats=[_fresh_heartbeat()],
        totals_row=(1000, 20, 2, latest, 0, 0, 0),
    )
    sender = _Sender()
    result = await evaluate_all_alerts(session, now=NOW, sender=sender)
    assert result["error_rate_breach"]["decision"] == "firing"
    # No latency samples recorded: honest insufficient data, no page.
    assert result["latency_breach"]["decision"] == "insufficient_data"
    assert result["worker_stale"]["decision"] == "resolved"
    assert result["security_unacknowledged"]["decision"] == "resolved"
    assert result["paging"] == [
        {
            "alert_key": "error_rate_breach",
            "event": "firing",
            "status": "sent",
            "http_status": 200,
            "error": None,
        }
    ]
    assert len(sender.calls) == 1


async def test_scheduled_pass_skips_when_another_runner_holds_the_lock():
    session = _FakeSession(dialect="postgresql", lock_acquired=False)
    result = await run_scheduled_evaluation(session, now=NOW, sender=_Sender())
    assert result is None
    assert session.lock_statements == ["lock"]
    assert session.rollbacks == 1
    assert session.alerts == {}


async def test_scheduled_pass_releases_the_lock(monkeypatch):
    monkeypatch.delenv("ORAONE_OPERATOR_ALERT_WEBHOOK_URL", raising=False)
    latest = NOW.replace(minute=0, second=0, microsecond=0)
    session = _FakeSession(
        heartbeats=[_fresh_heartbeat()],
        totals_row=(1000, 1, 2, latest, 0, 0, 0),
        dialect="postgresql",
        lock_acquired=True,
    )
    result = await run_scheduled_evaluation(session, now=NOW, sender=_Sender())
    assert result is not None
    assert result["error_rate_breach"]["decision"] == "resolved"
    assert session.lock_statements == ["lock", "unlock"]


def test_worker_and_api_start_the_evaluation_loop():
    worker_source = (BACKEND / "worker.py").read_text(encoding="utf-8")
    server_source = (BACKEND / "server.py").read_text(encoding="utf-8")
    assert "start_alert_evaluation()" in worker_source
    assert '"alert-evaluation"' in worker_source  # watched loop
    assert "start_alert_evaluation()" in server_source
    assert "stop_alert_evaluation()" in server_source


# --------------------------------------------------------------------------- #
# Migration shape
# --------------------------------------------------------------------------- #


def test_migration_0096_adds_paging_columns_only():
    path = BACKEND / "alembic/versions/20261229_0096_operational_alert_paging.py"
    spec = importlib.util.spec_from_file_location("migration_0096", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0096_operational_alert_paging"
    assert module.down_revision == "0095_inbound_call_settling"
    source = path.read_text(encoding="utf-8")
    for column in (
        "last_paged_at",
        "last_page_status",
        "last_page_event",
        "last_paged_severity",
        "last_page_http_status",
        "last_page_error",
        "page_count",
    ):
        assert column in source
    # Columns inherit the service-only RLS from 0094; the migration
    # must not create or widen any policy, grant or table.
    assert "CREATE POLICY" not in source
    assert "GRANT" not in source
    assert "create_table" not in source
