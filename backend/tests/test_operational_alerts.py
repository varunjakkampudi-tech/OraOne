"""Operational alerts + error-rate breach evaluation (checklist section 2).

Covers the shared alert mechanism (upsert insert / increment /
reopen, idempotent resolve, list filter), the breach evaluator over
persisted hourly buckets (fires above the 0.5% target with volume,
stays silent below the volume floor, resolves on recovery, never
resolves on insufficient or unreadable data), the platform-admin
gating and audit logging of the endpoints, and migration 0094's
service-only RLS shape. No live PostgreSQL: fake sessions in the
same contract style as the security-triage and request-bucket
suites.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from app.database.models.operations import (
    OperationalAlert,
    OperationalAlertKind,
    OperationalAlertStatus,
)
from app.services.operational_alerts import (
    ERROR_RATE_MIN_REQUESTS,
    alert_dict,
    evaluate_error_rate_breach,
    list_alerts,
    resolve_alert,
    upsert_alert,
)

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 29, 2, 37, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()


class _FakeSession:
    """In-memory session: alerts by key plus a bucket-totals row.

    ``totals_row`` is the aggregate row ``persisted_totals`` reads
    (total, errors, bucket_count, latest_bucket_start, latency_samples,
    latency_total_ms, latency_max_ms); ``fail_totals``
    makes that read raise like an unmigrated/unreadable store.
    """

    def __init__(self, alerts=(), *, totals_row=None, fail_totals=False):
        self.alerts = {row.alert_key: row for row in alerts}
        self.totals_row = totals_row
        self.fail_totals = fail_totals
        self.info: dict = {}
        self.commits = 0
        self.flushes = 0
        self.rollbacks = 0
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        for key, row in self.alerts.items():
            if key in values:
                return row
        return None

    async def scalars(self, stmt):
        values = list(stmt.compile().params.values())
        rows = sorted(
            self.alerts.values(),
            key=lambda r: r.last_evaluated_at,
            reverse=True,
        )
        for status in OperationalAlertStatus.ALL:
            if status in values:
                rows = [r for r in rows if r.status == status]
        limit = next((v for v in values if isinstance(v, int)), None)
        if limit is not None:
            rows = rows[:limit]
        return SimpleNamespace(all=lambda: rows)

    def add(self, row):
        if row.id is None:
            row.id = uuid.uuid4()
        self.alerts[row.alert_key] = row

    async def flush(self):
        self.flushes += 1

    async def execute(self, stmt):
        if self.fail_totals:
            raise ConnectionError("relation does not exist")
        row = self.totals_row
        return SimpleNamespace(one=lambda: row)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _totals(total: int, errors: int):
    latest = NOW.replace(minute=0, second=0, microsecond=0)
    # Zero latency samples: this suite exercises the error-rate path.
    return (total, errors, 2, latest, 0, 0, 0)


async def _fire(session, *, now=NOW, summary="first"):
    return await upsert_alert(
        session,
        alert_key="error_rate_breach",
        kind=OperationalAlertKind.ERROR_RATE_BREACH,
        severity="high",
        summary=summary,
        details={"error_rate_pct": 2.0},
        now=now,
    )


# --------------------------------------------------------------------------- #
# Shared alert mechanism
# --------------------------------------------------------------------------- #
async def test_upsert_inserts_firing_alert_without_committing():
    session = _FakeSession()
    row = await _fire(session)
    assert row.status == OperationalAlertStatus.FIRING
    assert row.occurrence_count == 1
    assert row.first_fired_at == NOW
    assert row.last_evaluated_at == NOW
    assert row.resolved_at is None
    assert session.flushes == 1
    assert session.commits == 0  # caller owns the transaction


async def test_upsert_still_firing_updates_and_increments():
    session = _FakeSession()
    first = await _fire(session)
    later = NOW + timedelta(minutes=15)
    again = await _fire(session, now=later, summary="still breaching")
    assert again is first
    assert again.occurrence_count == 2
    assert again.summary == "still breaching"
    assert again.first_fired_at == NOW  # episode start kept
    assert again.last_evaluated_at == later
    assert len(session.alerts) == 1


async def test_resolve_is_idempotent():
    session = _FakeSession()
    assert await resolve_alert(session, alert_key="missing", now=NOW) is False
    await _fire(session)
    assert await resolve_alert(
        session, alert_key="error_rate_breach", now=NOW + timedelta(hours=1)
    )
    row = session.alerts["error_rate_breach"]
    assert row.status == OperationalAlertStatus.RESOLVED
    assert row.resolved_at == NOW + timedelta(hours=1)
    # Already resolved: no second transition, timestamp preserved.
    assert (
        await resolve_alert(
            session, alert_key="error_rate_breach", now=NOW + timedelta(hours=2)
        )
        is False
    )
    assert row.resolved_at == NOW + timedelta(hours=1)
    assert session.commits == 0


async def test_upsert_reopens_resolved_alert_as_new_episode():
    session = _FakeSession()
    await _fire(session)
    await resolve_alert(
        session, alert_key="error_rate_breach", now=NOW + timedelta(hours=1)
    )
    reopened_at = NOW + timedelta(hours=3)
    row = await _fire(session, now=reopened_at, summary="breaching again")
    assert row.status == OperationalAlertStatus.FIRING
    assert row.resolved_at is None
    assert row.first_fired_at == reopened_at
    assert row.last_evaluated_at == reopened_at
    assert row.occurrence_count == 2
    assert row.summary == "breaching again"


async def test_list_alerts_filters_by_status_newest_first():
    session = _FakeSession()
    await _fire(session)
    await upsert_alert(
        session,
        alert_key="worker_stale:background-worker",
        kind=OperationalAlertKind.WORKER_STALE,
        severity="high",
        summary="worker stale",
        details=None,
        now=NOW + timedelta(minutes=5),
    )
    await resolve_alert(
        session, alert_key="error_rate_breach", now=NOW + timedelta(minutes=6)
    )
    firing = await list_alerts(session, status="firing")
    assert [r.alert_key for r in firing] == ["worker_stale:background-worker"]
    everything = await list_alerts(session, limit=1)
    assert len(everything) == 1
    assert everything[0].alert_key == "error_rate_breach"  # evaluated last
    payload = alert_dict(firing[0])
    assert payload["kind"] == "worker_stale"
    assert payload["details"] is None
    assert payload["resolved_at"] is None


# --------------------------------------------------------------------------- #
# Error-rate breach evaluation
# --------------------------------------------------------------------------- #
async def test_breach_fires_above_target_with_volume():
    # 20 of 1000 = 2.0% > 0.5% target, volume above the floor.
    session = _FakeSession(totals_row=_totals(1000, 20))
    result = await evaluate_error_rate_breach(session, now=NOW)
    assert result.decision == "firing"
    assert result.error_rate_pct == 2.0
    assert result.target_pct == 0.5
    assert result.total_requests == 1000
    assert result.server_errors == 20
    row = session.alerts["error_rate_breach"]
    assert row.status == OperationalAlertStatus.FIRING
    assert row.kind == OperationalAlertKind.ERROR_RATE_BREACH
    assert row.severity == "high"
    assert row.details["window_buckets"] == 2
    assert row.details["error_rate_pct"] == 2.0
    assert result.alert["alert_key"] == "error_rate_breach"
    assert session.commits == 0


async def test_breach_does_not_fire_below_volume_floor():
    # 5 of 10 = 50%, but far below the floor: a tiny sample must not page.
    session = _FakeSession(totals_row=_totals(10, 5))
    result = await evaluate_error_rate_breach(session, now=NOW)
    assert result.decision == "insufficient_data"
    assert result.min_requests == ERROR_RATE_MIN_REQUESTS
    assert session.alerts == {}


async def test_breach_resolves_when_rate_recovers():
    session = _FakeSession(totals_row=_totals(1000, 20))
    await evaluate_error_rate_breach(session, now=NOW)
    # 2 of 1000 = 0.2% <= 0.5% on sufficient volume: resolves.
    session.totals_row = _totals(1000, 2)
    result = await evaluate_error_rate_breach(session, now=NOW + timedelta(hours=1))
    assert result.decision == "resolved"
    assert result.resolved is True
    assert result.error_rate_pct == 0.2
    row = session.alerts["error_rate_breach"]
    assert row.status == OperationalAlertStatus.RESOLVED
    assert row.resolved_at == NOW + timedelta(hours=1)
    # A further healthy pass is a no-op resolution.
    again = await evaluate_error_rate_breach(session, now=NOW + timedelta(hours=2))
    assert again.decision == "resolved"
    assert again.resolved is False


async def test_insufficient_data_never_resolves_firing_alert():
    session = _FakeSession(totals_row=_totals(1000, 20))
    await evaluate_error_rate_breach(session, now=NOW)
    # Quiet window: 0 errors but below the floor is not recovery proof.
    session.totals_row = _totals(3, 0)
    result = await evaluate_error_rate_breach(session, now=NOW + timedelta(hours=1))
    assert result.decision == "insufficient_data"
    assert session.alerts["error_rate_breach"].status == "firing"


async def test_no_data_never_resolves_firing_alert():
    session = _FakeSession(totals_row=_totals(1000, 20))
    await evaluate_error_rate_breach(session, now=NOW)
    session.fail_totals = True
    result = await evaluate_error_rate_breach(session, now=NOW + timedelta(hours=1))
    assert result.decision == "no_data"
    assert result.total_requests is None
    assert result.error_rate_pct is None
    assert session.alerts["error_rate_breach"].status == "firing"


async def test_rate_exactly_at_target_does_not_fire():
    # 5 of 1000 = 0.5%: at target, not above it.
    session = _FakeSession(totals_row=_totals(1000, 5))
    result = await evaluate_error_rate_breach(session, now=NOW)
    assert result.decision == "resolved"
    assert result.error_rate_pct == 0.5
    assert session.alerts == {}


# --------------------------------------------------------------------------- #
# Routes: gating, audit, commit ownership
# --------------------------------------------------------------------------- #
def test_alert_routes_are_platform_admin_gated():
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

    assert get_platform_admin in deps("/api/super-admin/alerts", "GET")
    assert get_platform_admin in deps(
        "/api/super-admin/alerts/evaluate-error-rate", "POST"
    )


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


async def test_evaluate_route_commits_and_audits(monkeypatch):
    monkeypatch.delenv("ORAONE_OPERATOR_ALERT_WEBHOOK_URL", raising=False)
    from app.api.super_admin.operations import post_evaluate_error_rate
    from app.services import audit as audit_service

    session = _FakeSession(totals_row=_totals(1000, 20))
    audit_service._PENDING.clear()
    payload = await post_evaluate_error_rate(
        _request(), admin=_admin_context(), db=session
    )
    assert payload["decision"] == "firing"
    assert payload["alert"]["status"] == "firing"
    # Evaluation commit plus the firing alert's paging record
    # (no webhook configured in this test).
    assert session.commits == 2
    assert payload["paging"][0]["status"] == "not_configured"
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["resource"] == "platform_operational_alert"
    assert records[0]["resource_id"] == "error_rate_breach"
    assert records[0]["after"]["decision"] == "firing"


async def test_list_route_returns_alerts_and_audits_read():
    from app.api.super_admin.operations import get_alerts
    from app.services import audit as audit_service

    session = _FakeSession()
    await _fire(session)
    audit_service._PENDING.clear()
    payload = await get_alerts(
        status_filter="firing", limit=50, admin=_admin_context(), db=session
    )
    assert [a["alert_key"] for a in payload["alerts"]] == ["error_rate_breach"]
    assert payload["status_filter"] == "firing"
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["action"] == "read"
    assert records[0]["resource"] == "platform_operational_alerts"


# --------------------------------------------------------------------------- #
# Migration shape
# --------------------------------------------------------------------------- #
def test_migration_0094_shape():
    path = BACKEND / "alembic" / "versions" / "20261229_0094_operational_alerts.py"
    spec = importlib.util.spec_from_file_location("migration_0094", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0094_operational_alerts"
    assert module.down_revision == "0093_security_event_triage"
    assert module.GLOBAL_TABLES == ("operational_alerts",)
    assert module.SERVICE_ONLY_TABLES == ("operational_alerts",)
    source = path.read_text(encoding="utf-8")
    for column in (
        "alert_key",
        "kind",
        "severity",
        "status",
        "summary",
        "details",
        "first_fired_at",
        "last_evaluated_at",
        "resolved_at",
        "occurrence_count",
    ):
        assert f'"{column}"' in source
    assert "uq_operational_alerts_alert_key" in source
    assert "ck_operational_alerts_status" in source
    assert "ck_operational_alerts_occurrence_count" in source
    # Service-only RLS, same shape as 0091/0092.
    assert "ENABLE ROW LEVEL SECURITY" in source
    assert "FORCE ROW LEVEL SECURITY" in source
    assert "current_setting('app.bypass_rls', true) = 'on'" in source
    assert "GRANT SELECT, INSERT, UPDATE, DELETE" in source
    assert "TO oraone_app" in source
    assert 'op.drop_table("operational_alerts")' in source


def test_model_contract():
    table = OperationalAlert.__table__
    assert table.name == "operational_alerts"
    assert table.c.alert_key.type.length == 128
    assert table.c.kind.type.length == 48
    assert table.c.severity.type.length == 16
    assert table.c.status.type.length == 16
    assert not table.c.alert_key.nullable
    assert table.c.details.nullable
    assert table.c.resolved_at.nullable
    assert OperationalAlertKind.ALL == (
        "error_rate_breach",
        "latency_breach",
        "worker_stale",
        "security_unacknowledged",
        "backup_stale",
    )
    assert OperationalAlertStatus.ALL == ("firing", "resolved")
