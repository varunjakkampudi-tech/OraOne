"""Latency breach alerting over persisted hourly buckets.

Covers duration recording into the buckets (sample count / summed ms /
slowest response, counts-only when no duration is supplied), the
latency evaluator (fires above the threshold with enough samples,
resolves at or below it, stays silent on insufficient or unreadable
data, reports ``disabled`` when the threshold is configured to 0),
threshold parsing from the environment, the platform-admin route,
and migration 0097's shape. No live PostgreSQL: fake sessions in the
same contract style as the operational-alerts suite.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.database.models.operations import OperationalAlertStatus
from app.services import request_buckets
from app.services.operational_alerts import (
    DEFAULT_LATENCY_THRESHOLD_MS,
    LATENCY_MIN_SAMPLES,
    evaluate_latency_breach,
    latency_threshold_ms_from_env,
)
from app.services.request_buckets import (
    bucket_start_for,
    note_request,
    pending_counts,
    reset_pending,
)

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 29, 14, 37, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()


@pytest.fixture(autouse=True)
def _clean_pending():
    reset_pending()
    yield
    reset_pending()


class _FakeSession:
    """In-memory session: alerts by key plus a bucket-totals row."""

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


def _totals(samples: int, avg_ms: int, *, max_ms: int | None = None):
    """Bucket aggregate row: every request carries a duration sample."""
    latest = NOW.replace(minute=0, second=0, microsecond=0)
    return (
        samples,
        0,
        2,
        latest,
        samples,
        samples * avg_ms,
        max_ms if max_ms is not None else avg_ms,
    )


# --------------------------------------------------------------------------- #
# Duration recording into buckets
# --------------------------------------------------------------------------- #
async def test_note_request_aggregates_durations():
    await note_request(200, duration_ms=100, now=NOW, monotonic=0.0)
    await note_request(200, duration_ms=300, now=NOW, monotonic=0.0)
    await note_request(503, duration_ms=2000, now=NOW, monotonic=0.0)
    assert pending_counts() == {bucket_start_for(NOW): (3, 1, 3, 2400, 2000)}


async def test_note_request_without_duration_records_counts_only():
    await note_request(200, now=NOW, monotonic=0.0)
    await note_request(200, duration_ms=-5, now=NOW, monotonic=0.0)
    # No latency sample is invented for either response.
    assert pending_counts() == {bucket_start_for(NOW): (2, 0, 0, 0, 0)}


async def test_flush_failure_restores_latency_aggregates():
    await note_request(200, duration_ms=750, now=NOW, monotonic=0.0)

    class _DeadSession:
        info: dict = {}
        bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, stmt, params=None):
            raise ConnectionError("connection dropped")

        async def commit(self):  # pragma: no cover - never reached
            raise AssertionError

    assert not await request_buckets.flush_pending(
        session_factory=lambda: _DeadSession(), monotonic=1.0
    )
    assert pending_counts() == {bucket_start_for(NOW): (1, 0, 1, 750, 750)}


# --------------------------------------------------------------------------- #
# Threshold configuration
# --------------------------------------------------------------------------- #
def test_threshold_from_env_defaults_clamps_and_disables():
    assert latency_threshold_ms_from_env({}) == DEFAULT_LATENCY_THRESHOLD_MS
    assert (
        latency_threshold_ms_from_env({"ORAONE_LATENCY_ALERT_THRESHOLD_MS": "2500"})
        == 2500
    )
    assert (
        latency_threshold_ms_from_env({"ORAONE_LATENCY_ALERT_THRESHOLD_MS": "0"})
        is None
    )
    assert (
        latency_threshold_ms_from_env({"ORAONE_LATENCY_ALERT_THRESHOLD_MS": "5"}) == 50
    )
    assert (
        latency_threshold_ms_from_env({"ORAONE_LATENCY_ALERT_THRESHOLD_MS": "999999"})
        == 60_000
    )
    assert (
        latency_threshold_ms_from_env({"ORAONE_LATENCY_ALERT_THRESHOLD_MS": "soon"})
        == DEFAULT_LATENCY_THRESHOLD_MS
    )


# --------------------------------------------------------------------------- #
# Latency evaluation
# --------------------------------------------------------------------------- #
async def test_latency_fires_above_threshold_with_samples():
    session = _FakeSession(totals_row=_totals(1000, 1500, max_ms=9000))
    result = await evaluate_latency_breach(session, now=NOW)
    assert result.decision == "firing"
    assert result.avg_latency_ms == 1500.0
    assert result.max_latency_ms == 9000
    assert result.threshold_ms == DEFAULT_LATENCY_THRESHOLD_MS
    assert result.latency_sample_count == 1000
    row = session.alerts["latency_breach"]
    assert row.kind == "latency_breach"
    assert row.severity == "medium"
    assert row.status == OperationalAlertStatus.FIRING
    assert row.details["avg_latency_ms"] == 1500.0
    assert row.details["min_samples"] == LATENCY_MIN_SAMPLES
    assert result.alert is not None
    assert result.alert["alert_key"] == "latency_breach"
    assert session.commits == 0  # caller owns the transaction


async def test_latency_at_threshold_resolves_not_fires():
    session = _FakeSession(totals_row=_totals(1000, 2000))
    await evaluate_latency_breach(session, now=NOW)
    assert session.alerts["latency_breach"].status == "firing"
    # Average exactly at the threshold is within it: resolve.
    session.totals_row = _totals(1000, DEFAULT_LATENCY_THRESHOLD_MS)
    result = await evaluate_latency_breach(session, now=NOW + timedelta(hours=1))
    assert result.decision == "resolved"
    assert result.resolved is True
    assert session.alerts["latency_breach"].status == "resolved"


async def test_latency_below_threshold_without_alert_is_quiet():
    session = _FakeSession(totals_row=_totals(500, 120))
    result = await evaluate_latency_breach(session, now=NOW)
    assert result.decision == "resolved"
    assert result.resolved is False
    assert session.alerts == {}


async def test_latency_insufficient_samples_never_fires_or_resolves():
    # Slow but too few samples: silent.
    session = _FakeSession(totals_row=_totals(LATENCY_MIN_SAMPLES - 1, 5000))
    result = await evaluate_latency_breach(session, now=NOW)
    assert result.decision == "insufficient_data"
    assert result.avg_latency_ms == 5000.0
    assert session.alerts == {}
    # Fire first, then a quiet window must not clear the alert.
    session.totals_row = _totals(1000, 2000)
    await evaluate_latency_breach(session, now=NOW)
    session.totals_row = _totals(3, 50)
    result = await evaluate_latency_breach(session, now=NOW + timedelta(hours=1))
    assert result.decision == "insufficient_data"
    assert session.alerts["latency_breach"].status == "firing"


async def test_latency_zero_samples_is_insufficient_not_zero_average():
    # Buckets recorded before duration capture hold zero samples.
    latest = NOW.replace(minute=0, second=0, microsecond=0)
    session = _FakeSession(totals_row=(1000, 0, 2, latest, 0, 0, 0))
    result = await evaluate_latency_breach(session, now=NOW)
    assert result.decision == "insufficient_data"
    assert result.latency_sample_count == 0
    assert result.avg_latency_ms is None
    assert result.max_latency_ms is None
    assert session.alerts == {}


async def test_latency_unreadable_buckets_never_resolve():
    session = _FakeSession(totals_row=_totals(1000, 2000))
    await evaluate_latency_breach(session, now=NOW)
    session.fail_totals = True
    result = await evaluate_latency_breach(session, now=NOW + timedelta(hours=1))
    assert result.decision == "no_data"
    assert result.avg_latency_ms is None
    assert session.alerts["latency_breach"].status == "firing"
    assert session.rollbacks == 1


async def test_latency_disabled_decision_touches_nothing(monkeypatch):
    monkeypatch.setenv("ORAONE_LATENCY_ALERT_THRESHOLD_MS", "0")
    # Even unreadable buckets are not consulted while disabled.
    session = _FakeSession(fail_totals=True)
    result = await evaluate_latency_breach(session, now=NOW)
    assert result.decision == "disabled"
    assert result.threshold_ms is None
    assert result.avg_latency_ms is None
    assert session.alerts == {}
    assert session.rollbacks == 0
    # Explicit zero forces the same decision without the environment.
    monkeypatch.delenv("ORAONE_LATENCY_ALERT_THRESHOLD_MS")
    result = await evaluate_latency_breach(session, now=NOW, threshold_ms=0)
    assert result.decision == "disabled"


async def test_latency_custom_threshold():
    session = _FakeSession(totals_row=_totals(1000, 800))
    result = await evaluate_latency_breach(session, now=NOW, threshold_ms=500)
    assert result.decision == "firing"
    assert result.threshold_ms == 500


# --------------------------------------------------------------------------- #
# Route: gating, audit, paging outcome
# --------------------------------------------------------------------------- #
def test_latency_route_is_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    matches = [
        r
        for r in router.routes
        if getattr(r, "path", "") == "/api/super-admin/alerts/evaluate-latency"
        and "POST" in r.methods
    ]
    assert len(matches) == 1
    assert get_platform_admin in [d.call for d in matches[0].dependant.dependencies]


async def test_latency_route_fires_audits_and_reports_paging(monkeypatch):
    monkeypatch.delenv("ORAONE_OPERATOR_ALERT_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("ORAONE_LATENCY_ALERT_THRESHOLD_MS", raising=False)
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import post_evaluate_latency
    from app.database.models.user import UserRole
    from app.services import audit as audit_service

    session = _FakeSession(totals_row=_totals(1000, 2000))

    # Paging snapshots read alerts through scalars(); serve them here.
    async def scalars(stmt):
        return SimpleNamespace(all=lambda: list(session.alerts.values()))

    session.scalars = scalars  # type: ignore[attr-defined]
    audit_service._PENDING.clear()
    payload = await post_evaluate_latency(
        SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={}),
        admin=PlatformAdminContext(
            user_id=ADMIN_ID,
            auth_subject="admin-subject",
            email="admin@example.test",
            full_name="Platform Admin",
            role=UserRole.admin,
        ),
        db=session,
    )
    assert payload["decision"] == "firing"
    assert payload["avg_latency_ms"] == 2000.0
    # No webhook configured: recorded only, honestly reported.
    assert payload["paging"] == [
        {
            "alert_key": "latency_breach",
            "event": "firing",
            "status": "not_configured",
            "http_status": None,
            "error": None,
        }
    ]
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["resource_id"] == "latency_breach"
    assert records[0]["after"]["decision"] == "firing"


# --------------------------------------------------------------------------- #
# Migration shape
# --------------------------------------------------------------------------- #
def test_migration_0097_adds_latency_columns_only():
    path = BACKEND / "alembic/versions/20261229_0097_request_bucket_latency.py"
    spec = importlib.util.spec_from_file_location("migration_0097", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0097_request_bucket_latency"
    assert module.down_revision == "0096_operational_alert_paging"

    added: list[str] = []
    dropped: list[str] = []
    constraints: list[str] = []
    original = module.op
    module.op = SimpleNamespace(
        add_column=lambda table, column: added.append(f"{table}.{column.name}"),
        drop_column=lambda table, name: dropped.append(f"{table}.{name}"),
        create_check_constraint=lambda name, table, condition: constraints.append(name),
        drop_constraint=lambda name, table, type_=None: constraints.append(
            f"drop:{name}"
        ),
    )
    try:
        module.upgrade()
        module.downgrade()
    finally:
        module.op = original
    assert added == [
        "request_hourly_buckets.latency_sample_count",
        "request_hourly_buckets.latency_total_ms",
        "request_hourly_buckets.latency_max_ms",
    ]
    assert dropped == [
        "request_hourly_buckets.latency_max_ms",
        "request_hourly_buckets.latency_total_ms",
        "request_hourly_buckets.latency_sample_count",
    ]
    assert "ck_request_hourly_buckets_latency_samples" in constraints
    assert "drop:ck_request_hourly_buckets_latency_ms" in constraints
