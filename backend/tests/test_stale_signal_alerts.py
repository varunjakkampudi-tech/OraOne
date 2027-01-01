"""Stale-signal alerts: worker, security-event and backup staleness.

Covers every evaluator on the shared ``operational_alerts`` record
(stale fires, fresh resolves, never-seen/never-recorded and
unreadable data fire and resolve nothing; aged open high/critical
security events fire with critical escalation, low/medium and
acknowledged/resolved events never count, clearing resolves;
recorded backups fire when the latest attempt failed or the last
success is past the staleness threshold), the combined evaluator,
and the platform-admin gating, commit ownership and audit logging
of the endpoints. No live PostgreSQL: fake sessions in the same
contract style as the operational-alerts suite, resolving selects
by table and bound parameters.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.database.models.operations import (
    BackupRecordKind,
    BackupRecordStatus,
    BackupStatusRecord,
    OperationalAlertStatus,
    SecurityEvent,
    SecurityEventStatus,
    WorkerHeartbeat,
)
from app.services.operational_alerts import upsert_alert
from app.services.platform_admin.backup_records import BACKUP_STALE_AFTER_HOURS
from app.services.stale_signal_alerts import (
    SECURITY_EVENT_IDS_CAP,
    SECURITY_UNACKNOWLEDGED_AFTER_HOURS,
    evaluate_backup_stale,
    evaluate_security_unacknowledged,
    evaluate_stale_signals,
    evaluate_worker_stale,
)
from app.services.worker_heartbeat import STALE_AFTER_SECONDS

NOW = datetime(2026, 12, 29, 2, 37, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()


class _FakeSession:
    """In-memory session: alerts by key, heartbeat rows, security events.

    ``scalars`` dispatches on the selected table and applies the
    bound parameters the way the SQL would (heartbeat rows most
    recent first with the limit; security events filtered by the
    status/severity/cutoff parameters, oldest first), so the
    evaluator's own query shape is what decides the result.
    ``fail_table`` makes reads of that table raise like an
    unmigrated/unreadable store. ``totals_row`` serves the
    error-rate evaluator's aggregate read for evaluate-all.
    """

    def __init__(
        self,
        *,
        heartbeats=(),
        events=(),
        backups=(),
        fail_table=None,
        totals_row=None,
    ):
        self.alerts: dict = {}
        self.heartbeats = list(heartbeats)
        self.events = list(events)
        self.backups = list(backups)
        self.fail_table = fail_table
        self.totals_row = totals_row
        self.info: dict = {}
        self.commits = 0
        self.flushes = 0
        self.rollbacks = 0
        self.security_params: list = []
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        if "backup_status_records" in str(stmt):
            if self.fail_table == "backup_status_records":
                raise ConnectionError("relation does not exist")
            rows = [
                row
                for row in self.backups
                if row.kind in values
                and (
                    row.status in values
                    or not any(v in BackupRecordStatus.ALL for v in values)
                )
            ]
            rows.sort(key=lambda r: r.occurred_at, reverse=True)
            return rows[0] if rows else None
        for key, row in self.alerts.items():
            if key in values:
                return row
        return None

    async def scalars(self, stmt):
        sql = str(stmt)
        values = []
        for value in stmt.compile().params.values():
            # IN (...) compiles to one list parameter; flatten it.
            if isinstance(value, (list, tuple)):
                values.extend(value)
            else:
                values.append(value)
        if "operational_alerts" in sql:
            rows = sorted(self.alerts.values(), key=lambda r: r.alert_key)
            keys = [v for v in values if isinstance(v, str)]
            if keys:
                rows = [r for r in rows if r.alert_key in keys]
            return SimpleNamespace(all=lambda: rows)
        if "worker_heartbeats" in sql:
            if self.fail_table == "worker_heartbeats":
                raise ConnectionError("relation does not exist")
            rows = sorted(self.heartbeats, key=lambda r: r.last_seen_at, reverse=True)
            limit = next((v for v in values if isinstance(v, int)), None)
            if limit is not None:
                rows = rows[:limit]
            return SimpleNamespace(all=lambda: rows)
        if "security_events" in sql:
            if self.fail_table == "security_events":
                raise ConnectionError("relation does not exist")
            self.security_params = values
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
        raise AssertionError(f"unexpected scalars select: {sql}")

    def add(self, row):
        if row.id is None:
            row.id = uuid.uuid4()
        self.alerts[row.alert_key] = row

    async def flush(self):
        self.flushes += 1

    async def execute(self, stmt):
        row = self.totals_row
        return SimpleNamespace(one=lambda: row)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _heartbeat(*, pid=4242, age_seconds=10, hostname="worker-host", at=NOW):
    return WorkerHeartbeat(
        id=uuid.uuid4(),
        worker_name="background-worker",
        hostname=hostname,
        pid=pid,
        version="1.0.0",
        started_at=at - timedelta(hours=2),
        last_seen_at=at - timedelta(seconds=age_seconds),
        heartbeat_count=7,
    )


def _event(
    *,
    severity="high",
    status=SecurityEventStatus.OPEN,
    age_hours=48,
    at=NOW,
):
    return SecurityEvent(
        id=uuid.uuid4(),
        severity=severity,
        event_type="suspicious_activity",
        title="Repeated failed sign-ins",
        description="must never reach alert details",
        status=status,
        created_at=at - timedelta(hours=age_hours),
    )


def _backup(*, status=BackupRecordStatus.SUCCEEDED, age_hours=2, at=NOW):
    return BackupStatusRecord(
        id=uuid.uuid4(),
        kind=BackupRecordKind.BACKUP,
        status=status,
        mode="scheduled",
        occurred_at=at - timedelta(hours=age_hours),
        size_bytes=12345 if status == BackupRecordStatus.SUCCEEDED else None,
        location_label="host backup directory",
        error_code="pg_dump_failed" if status == BackupRecordStatus.FAILED else None,
        source="host",
        created_at=at - timedelta(hours=age_hours),
    )


async def _seed_firing(session, *, alert_key, kind):
    return await upsert_alert(
        session,
        alert_key=alert_key,
        kind=kind,
        severity="high",
        summary="already firing",
        details=None,
        now=NOW - timedelta(hours=1),
    )


# --------------------------------------------------------------------------- #
# Worker staleness
# --------------------------------------------------------------------------- #
async def test_stale_worker_fires_single_platform_alert():
    session = _FakeSession(
        heartbeats=[
            _heartbeat(pid=1, age_seconds=STALE_AFTER_SECONDS + 600),
            _heartbeat(pid=2, age_seconds=STALE_AFTER_SECONDS + 3600),
        ]
    )
    result = await evaluate_worker_stale(session, now=NOW)
    assert result.decision == "firing"
    assert result.worker_status == "stale"
    assert result.stale_after_seconds == STALE_AFTER_SECONDS
    assert result.last_seen_age_seconds == STALE_AFTER_SECONDS + 600
    assert result.alive_count == 0
    assert result.stale_count == 2
    # One platform alert, not one per dead process row.
    assert list(session.alerts) == ["worker_stale"]
    row = session.alerts["worker_stale"]
    assert row.kind == "worker_stale"
    assert row.severity == "high"
    assert row.status == OperationalAlertStatus.FIRING
    assert row.details["last_seen_age_seconds"] == STALE_AFTER_SECONDS + 600
    workers = row.details["workers"]
    assert [w["pid"] for w in workers] == [1, 2]  # most recent first
    assert workers[0]["worker_name"] == "background-worker"
    assert workers[0]["hostname"] == "worker-host"
    assert workers[0]["version"] == "1.0.0"
    assert workers[0]["state"] == "stale"
    assert result.alert["alert_key"] == "worker_stale"
    assert session.commits == 0  # caller owns the transaction


async def test_fresh_heartbeat_resolves_firing_alert():
    session = _FakeSession(
        heartbeats=[_heartbeat(age_seconds=STALE_AFTER_SECONDS + 600)]
    )
    await evaluate_worker_stale(session, now=NOW)
    later = NOW + timedelta(minutes=10)
    session.heartbeats = [
        _heartbeat(pid=99, age_seconds=5, at=later),
        _heartbeat(pid=1, age_seconds=STALE_AFTER_SECONDS + 900),
    ]
    result = await evaluate_worker_stale(session, now=later)
    assert result.decision == "resolved"
    assert result.worker_status == "alive"
    assert result.resolved is True
    row = session.alerts["worker_stale"]
    assert row.status == OperationalAlertStatus.RESOLVED
    assert row.resolved_at == later
    # A further healthy pass is a no-op resolution.
    again = await evaluate_worker_stale(session, now=later + timedelta(seconds=30))
    assert again.decision == "resolved"
    assert again.resolved is False
    assert session.commits == 0


async def test_never_seen_worker_fires_nothing():
    session = _FakeSession(heartbeats=[])
    result = await evaluate_worker_stale(session, now=NOW)
    assert result.decision == "never_seen"
    assert result.worker_status == "never_seen"
    assert result.last_seen_age_seconds is None
    assert result.alert is None
    assert session.alerts == {}


async def test_never_seen_never_resolves_firing_alert():
    # Rows that once fired later disappearing (pruned, table reset)
    # is not evidence of recovery: the alert stays firing untouched.
    session = _FakeSession(heartbeats=[])
    seeded = await _seed_firing(session, alert_key="worker_stale", kind="worker_stale")
    result = await evaluate_worker_stale(session, now=NOW)
    assert result.decision == "never_seen"
    assert result.resolved is False
    assert seeded.status == OperationalAlertStatus.FIRING
    assert seeded.resolved_at is None
    assert seeded.occurrence_count == 1  # untouched, not re-evaluated


async def test_unreadable_heartbeats_never_resolve_firing_alert():
    session = _FakeSession(fail_table="worker_heartbeats")
    seeded = await _seed_firing(session, alert_key="worker_stale", kind="worker_stale")
    result = await evaluate_worker_stale(session, now=NOW)
    assert result.decision == "no_data"
    assert result.worker_status == "unknown"
    assert seeded.status == OperationalAlertStatus.FIRING
    assert seeded.resolved_at is None


# --------------------------------------------------------------------------- #
# Unacknowledged security events ageing
# --------------------------------------------------------------------------- #
async def test_aged_open_high_event_fires():
    event = _event(severity="high", age_hours=48)
    session = _FakeSession(events=[event])
    result = await evaluate_security_unacknowledged(session, now=NOW)
    assert result.decision == "firing"
    assert result.threshold_hours == SECURITY_UNACKNOWLEDGED_AFTER_HOURS == 24
    assert result.aged_count == 1
    assert result.counts_by_severity == {"high": 1}
    assert result.oldest_age_hours == 48.0
    row = session.alerts["security_unacknowledged"]
    assert row.kind == "security_unacknowledged"
    assert row.severity == "high"
    assert row.status == OperationalAlertStatus.FIRING
    assert row.details["event_ids"] == [str(event.id)]
    assert row.details["event_ids_truncated"] is False
    # No payload or personal data in the recorded details.
    assert "must never reach alert details" not in str(row.details)
    assert "Repeated failed sign-ins" not in str(row.details)
    # The query itself scopes to open high/critical before the cutoff.
    assert SecurityEventStatus.OPEN in session.security_params
    assert "high" in session.security_params
    assert "critical" in session.security_params
    assert NOW - timedelta(hours=24) in session.security_params
    assert session.commits == 0


async def test_aged_critical_event_escalates_severity():
    session = _FakeSession(
        events=[
            _event(severity="high", age_hours=30),
            _event(severity="critical", age_hours=72),
        ]
    )
    result = await evaluate_security_unacknowledged(session, now=NOW)
    assert result.decision == "firing"
    assert result.aged_count == 2
    assert result.counts_by_severity == {"high": 1, "critical": 1}
    assert result.oldest_age_hours == 72.0
    row = session.alerts["security_unacknowledged"]
    assert row.severity == "critical"
    # Oldest first in the recorded ids.
    assert row.details["oldest_created_at"] == (NOW - timedelta(hours=72)).isoformat()


async def test_recent_open_high_event_does_not_fire():
    session = _FakeSession(events=[_event(severity="high", age_hours=23)])
    result = await evaluate_security_unacknowledged(session, now=NOW)
    assert result.decision == "resolved"
    assert result.aged_count == 0
    assert session.alerts == {}


async def test_aged_low_and_medium_events_do_not_fire():
    session = _FakeSession(
        events=[
            _event(severity="low", age_hours=240),
            _event(severity="medium", age_hours=240),
            _event(severity="info", age_hours=240),
        ]
    )
    result = await evaluate_security_unacknowledged(session, now=NOW)
    assert result.decision == "resolved"
    assert result.aged_count == 0
    assert session.alerts == {}


async def test_acknowledged_and_resolved_aged_events_do_not_fire():
    session = _FakeSession(
        events=[
            _event(
                severity="critical",
                status=SecurityEventStatus.ACKNOWLEDGED,
                age_hours=240,
            ),
            _event(
                severity="high",
                status=SecurityEventStatus.RESOLVED,
                age_hours=240,
            ),
        ]
    )
    result = await evaluate_security_unacknowledged(session, now=NOW)
    assert result.decision == "resolved"
    assert result.aged_count == 0
    assert session.alerts == {}


async def test_security_alert_resolves_when_events_acknowledged():
    event = _event(severity="high", age_hours=48)
    session = _FakeSession(events=[event])
    await evaluate_security_unacknowledged(session, now=NOW)
    event.status = SecurityEventStatus.ACKNOWLEDGED
    later = NOW + timedelta(hours=1)
    result = await evaluate_security_unacknowledged(session, now=later)
    assert result.decision == "resolved"
    assert result.resolved is True
    row = session.alerts["security_unacknowledged"]
    assert row.status == OperationalAlertStatus.RESOLVED
    assert row.resolved_at == later
    again = await evaluate_security_unacknowledged(
        session, now=later + timedelta(hours=1)
    )
    assert again.decision == "resolved"
    assert again.resolved is False


async def test_event_ids_capped_but_counts_exact():
    events = [
        _event(severity="high", age_hours=48 + index)
        for index in range(SECURITY_EVENT_IDS_CAP + 5)
    ]
    session = _FakeSession(events=events)
    result = await evaluate_security_unacknowledged(session, now=NOW)
    assert result.aged_count == SECURITY_EVENT_IDS_CAP + 5
    assert result.counts_by_severity == {"high": SECURITY_EVENT_IDS_CAP + 5}
    row = session.alerts["security_unacknowledged"]
    assert len(row.details["event_ids"]) == SECURITY_EVENT_IDS_CAP
    assert row.details["event_ids_truncated"] is True
    assert row.details["aged_count"] == SECURITY_EVENT_IDS_CAP + 5


async def test_unreadable_security_events_never_resolve_firing_alert():
    session = _FakeSession(fail_table="security_events")
    seeded = await _seed_firing(
        session,
        alert_key="security_unacknowledged",
        kind="security_unacknowledged",
    )
    result = await evaluate_security_unacknowledged(session, now=NOW)
    assert result.decision == "no_data"
    assert result.aged_count is None
    assert seeded.status == OperationalAlertStatus.FIRING
    assert seeded.resolved_at is None


# --------------------------------------------------------------------------- #
# Combined evaluator
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# Recorded-backup staleness
# --------------------------------------------------------------------------- #
async def test_stale_recorded_backup_fires():
    session = _FakeSession(backups=[_backup(age_hours=BACKUP_STALE_AFTER_HOURS + 12)])
    result = await evaluate_backup_stale(session, now=NOW)
    assert result.decision == "firing"
    assert result.record_status == "stale"
    assert result.backup_stale is True
    alert = session.alerts["backup_stale"]
    assert alert.kind == "backup_stale"
    assert alert.severity == "high"
    assert alert.status == OperationalAlertStatus.FIRING
    # No location label or error detail reaches the alert record.
    assert "host backup directory" not in str(alert.details)
    assert "pg_dump_failed" not in str(alert.details)
    assert session.commits == 0


async def test_failed_latest_backup_attempt_fires():
    session = _FakeSession(
        backups=[
            _backup(age_hours=26),
            _backup(status=BackupRecordStatus.FAILED, age_hours=2),
        ]
    )
    result = await evaluate_backup_stale(session, now=NOW)
    assert result.decision == "firing"
    assert result.record_status == "failed"
    assert "latest recorded backup attempt failed" in (
        session.alerts["backup_stale"].summary
    )


async def test_failed_backup_with_no_success_fires():
    session = _FakeSession(
        backups=[_backup(status=BackupRecordStatus.FAILED, age_hours=2)]
    )
    result = await evaluate_backup_stale(session, now=NOW)
    assert result.decision == "firing"
    assert result.last_success_age_hours is None
    assert "no successful backup" in session.alerts["backup_stale"].summary


async def test_fresh_recorded_backup_resolves_firing_alert():
    session = _FakeSession(backups=[_backup(age_hours=2)])
    await _seed_firing(session, alert_key="backup_stale", kind="backup_stale")
    result = await evaluate_backup_stale(session, now=NOW)
    assert result.decision == "resolved"
    assert result.resolved is True
    assert session.alerts["backup_stale"].status == (OperationalAlertStatus.RESOLVED)


async def test_never_recorded_backup_fires_nothing():
    session = _FakeSession()
    result = await evaluate_backup_stale(session, now=NOW)
    assert result.decision == "never_recorded"
    assert session.alerts == {}


async def test_never_recorded_backup_never_resolves_firing_alert():
    session = _FakeSession()
    await _seed_firing(session, alert_key="backup_stale", kind="backup_stale")
    result = await evaluate_backup_stale(session, now=NOW)
    assert result.decision == "never_recorded"
    assert result.resolved is False
    assert session.alerts["backup_stale"].status == (OperationalAlertStatus.FIRING)


async def test_unreadable_backup_records_never_resolve_firing_alert():
    session = _FakeSession(fail_table="backup_status_records")
    await _seed_firing(session, alert_key="backup_stale", kind="backup_stale")
    result = await evaluate_backup_stale(session, now=NOW)
    assert result.decision == "no_data"
    assert result.record_status == "unknown"
    assert result.resolved is False
    assert session.alerts["backup_stale"].status == (OperationalAlertStatus.FIRING)


async def test_combined_evaluator_decides_each_condition_independently():
    session = _FakeSession(
        heartbeats=[_heartbeat(age_seconds=STALE_AFTER_SECONDS + 600)],
        events=[_event(severity="high", age_hours=48)],
    )
    result = await evaluate_stale_signals(session, now=NOW)
    assert result.worker_stale.decision == "firing"
    assert result.security_unacknowledged.decision == "firing"
    assert set(session.alerts) == {"worker_stale", "security_unacknowledged"}
    payload = result.to_dict()
    assert payload["worker_stale"]["alert"]["status"] == "firing"
    assert payload["security_unacknowledged"]["aged_count"] == 1
    assert payload["backup_stale"]["decision"] == "never_recorded"
    assert session.commits == 0

    # Worker recovers, security event still aged: only worker resolves.
    session.heartbeats = [
        _heartbeat(pid=99, age_seconds=5, at=NOW + timedelta(minutes=10))
    ]
    result = await evaluate_stale_signals(session, now=NOW + timedelta(minutes=10))
    assert result.worker_stale.decision == "resolved"
    assert result.security_unacknowledged.decision == "firing"
    assert session.alerts["worker_stale"].status == "resolved"
    assert session.alerts["security_unacknowledged"].status == "firing"
    assert session.alerts["security_unacknowledged"].occurrence_count == 2


# --------------------------------------------------------------------------- #
# Routes: gating, audit, commit ownership
# --------------------------------------------------------------------------- #
def test_stale_signal_routes_are_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    def deps(path, method):
        matches = [
            r
            for r in router.routes
            if getattr(r, "path", "") == path and method in r.methods
        ]
        assert len(matches) == 1, (path, method)
        return [d.call for d in matches[0].dependant.dependencies]

    assert get_platform_admin in deps(
        "/api/super-admin/alerts/evaluate-stale-signals", "POST"
    )
    assert get_platform_admin in deps("/api/super-admin/alerts/evaluate-all", "POST")


def _admin_context():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.database.models.user import UserRole

    return PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )


def _request():
    return SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={},
    )


async def test_evaluate_stale_signals_route_commits_and_audits(monkeypatch):
    monkeypatch.delenv("ORAONE_OPERATOR_ALERT_WEBHOOK_URL", raising=False)
    from app.api.super_admin.operations import post_evaluate_stale_signals
    from app.services import audit as audit_service

    # The route evaluates at wall-clock now; ages are relative to it.
    real_now = datetime.now(timezone.utc)
    session = _FakeSession(
        heartbeats=[_heartbeat(age_seconds=STALE_AFTER_SECONDS + 600, at=real_now)],
        events=[_event(severity="critical", age_hours=48, at=real_now)],
    )
    audit_service._PENDING.clear()
    payload = await post_evaluate_stale_signals(
        _request(), admin=_admin_context(), db=session
    )
    assert payload["worker_stale"]["decision"] == "firing"
    assert payload["security_unacknowledged"]["decision"] == "firing"
    assert payload["security_unacknowledged"]["alert"]["severity"] == "critical"
    # Evaluation commit plus one paging record per firing alert
    # (no webhook configured in this test).
    assert session.commits == 3
    assert {o["status"] for o in payload["paging"]} == {"not_configured"}
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["resource"] == "platform_operational_alert"
    assert records[0]["resource_id"] == "stale_signals"
    assert records[0]["after"]["worker_stale_decision"] == "firing"
    assert records[0]["after"]["security_aged_count"] == 1


async def test_evaluate_all_route_runs_every_condition_and_audits(monkeypatch):
    monkeypatch.delenv("ORAONE_OPERATOR_ALERT_WEBHOOK_URL", raising=False)
    from app.api.super_admin.operations import post_evaluate_all_alerts
    from app.services import audit as audit_service

    latest = NOW.replace(minute=0, second=0, microsecond=0)
    # 20 of 1000 = 2.0% breaches; worker fresh; no aged events. The
    # route evaluates at wall-clock now, so heartbeat/event ages are
    # relative to the real clock here, not the fixed NOW.
    real_now = datetime.now(timezone.utc)
    fresh = WorkerHeartbeat(
        id=uuid.uuid4(),
        worker_name="background-worker",
        hostname="worker-host",
        pid=4242,
        version="1.0.0",
        started_at=real_now - timedelta(hours=2),
        last_seen_at=real_now - timedelta(seconds=5),
        heartbeat_count=7,
    )
    session = _FakeSession(
        heartbeats=[fresh],
        events=[],
        totals_row=(1000, 20, 2, latest, 0, 0, 0),
    )
    audit_service._PENDING.clear()
    payload = await post_evaluate_all_alerts(
        _request(), admin=_admin_context(), db=session
    )
    assert payload["error_rate_breach"]["decision"] == "firing"
    assert payload["latency_breach"]["decision"] == "insufficient_data"
    assert payload["worker_stale"]["decision"] == "resolved"
    assert payload["security_unacknowledged"]["decision"] == "resolved"
    # Evaluation commit plus the firing alert's paging record.
    assert session.commits == 2
    assert payload["paging"] == [
        {
            "alert_key": "error_rate_breach",
            "event": "firing",
            "status": "not_configured",
            "http_status": None,
            "error": None,
        }
    ]
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["resource_id"] == "all"
    assert records[0]["after"]["error_rate_breach_decision"] == "firing"
