"""Availability/latency SLOs from persisted request buckets (section 17).

The window maths runs as pure functions, and the overview query runs
for real against an in-memory SQLite copy of ``request_hourly_buckets``
(the unit environment has no PostgreSQL; the aggregation is portable).
Empty and unreadable windows must never read as meeting the target,
and the route must be platform-admin gated and audit-logged.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.models.operations import RequestHourlyBucket
from app.services import request_buckets
from app.services.platform_admin.slo import (
    AVAILABILITY_TARGET_PCT,
    slo_overview,
    slo_window,
)

NOW = datetime(2026, 12, 31, 2, 30, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()


@pytest.fixture(autouse=True)
def _no_pending_buckets():
    request_buckets.reset_pending()
    yield
    request_buckets.reset_pending()


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        RequestHourlyBucket.__table__.create(engine)
        self._session = Session(engine)
        self._session.add_all(rows)
        self._session.commit()
        self.info: dict = {}

    async def execute(self, stmt):
        return self._session.execute(stmt)

    async def rollback(self):
        self._session.rollback()


def _bucket(hours_ago, total, errors, samples=0, total_ms=0, max_ms=0):
    return RequestHourlyBucket(
        bucket_start=NOW.replace(minute=0, second=0, microsecond=0)
        - timedelta(hours=hours_ago),
        total_requests=total,
        server_errors=errors,
        latency_sample_count=samples,
        latency_total_ms=total_ms,
        latency_max_ms=max_ms,
    )


def test_availability_target_is_the_error_rate_complement():
    from app.services.platform_admin.console import ERROR_RATE_TARGET_PCT

    assert AVAILABILITY_TARGET_PCT == 99.5
    assert AVAILABILITY_TARGET_PCT + ERROR_RATE_TARGET_PCT == 100.0


def test_window_met_with_error_budget_consumption():
    window = slo_window(
        {
            "total_requests": 10_000,
            "server_errors": 10,
            "latency_sample_count": 9_000,
            "avg_latency_ms": 250.0,
            "latency_max_ms": 4_000,
            "bucket_count": 24,
            "window_hours": 24,
            "window_start": "2026-12-30T03:00:00+00:00",
            "latest_bucket_start": "2026-12-31T02:00:00+00:00",
        },
        latency_threshold_ms=1000,
    )
    assert window["status"] == "met"
    assert window["availability_pct"] == 99.9
    assert window["error_rate_pct"] == 0.1
    # Budget at this volume: 0.5% of 10,000 = 50 errors; 10 used.
    assert window["error_budget_allowed_errors"] == 50.0
    assert window["error_budget_consumed_pct"] == 20.0
    assert window["error_budget_remaining_errors"] == 40.0
    assert window["latency_status"] == "met"


def test_window_breached_and_budget_overrun_is_negative():
    window = slo_window(
        {
            "total_requests": 1_000,
            "server_errors": 20,
            "latency_sample_count": 1_000,
            "avg_latency_ms": 1_500.0,
            "latency_max_ms": 9_000,
            "bucket_count": 24,
            "window_hours": 24,
        },
        latency_threshold_ms=1000,
    )
    assert window["status"] == "breached"
    assert window["availability_pct"] == 98.0
    assert window["error_budget_allowed_errors"] == 5.0
    assert window["error_budget_consumed_pct"] == 400.0
    assert window["error_budget_remaining_errors"] == -15.0
    assert window["latency_status"] == "breached"


def test_empty_window_is_no_data_never_100_percent():
    window = slo_window(
        {
            "total_requests": 0,
            "server_errors": 0,
            "latency_sample_count": 0,
            "avg_latency_ms": None,
            "latency_max_ms": 0,
            "bucket_count": 0,
            "window_hours": 720,
        },
        latency_threshold_ms=1000,
    )
    assert window["status"] == "no_data"
    assert window["availability_pct"] is None
    assert window["error_budget_allowed_errors"] is None
    assert window["latency_status"] == "no_data"
    assert window["latency_max_ms"] is None


def test_unreadable_buckets_and_disabled_latency_are_distinct():
    window = slo_window(None, latency_threshold_ms=None)
    assert window["status"] == "unavailable"
    assert window["availability_pct"] is None
    assert window["total_requests"] is None

    disabled = slo_window(
        {
            "total_requests": 100,
            "server_errors": 0,
            "latency_sample_count": 100,
            "avg_latency_ms": 5_000.0,
            "latency_max_ms": 9_000,
            "bucket_count": 1,
            "window_hours": 24,
        },
        latency_threshold_ms=None,
    )
    assert disabled["status"] == "met"
    assert disabled["latency_status"] == "disabled"


async def test_overview_measures_windows_from_real_buckets():
    session = _SqliteBackedSession(
        [
            # Inside every window: 2,000 requests, 4 errors, mean 200ms.
            _bucket(1, 2_000, 4, samples=2_000, total_ms=400_000, max_ms=3_000),
            # Inside 7d/30d only.
            _bucket(48, 1_000, 0, samples=1_000, total_ms=100_000, max_ms=900),
            # Inside 30d only, heavy errors.
            _bucket(24 * 20, 1_000, 100, samples=0),
            # Outside every window: must not be counted.
            _bucket(24 * 40, 5_000, 5_000, samples=5_000, total_ms=1, max_ms=1),
        ]
    )

    overview = await slo_overview(session, now=NOW, env={})

    assert overview["generated_at"] == NOW.isoformat()
    assert overview["targets"]["availability_target_pct"] == 99.5
    assert overview["targets"]["error_rate_target_pct"] == 0.5
    assert overview["targets"]["latency_threshold_ms"] == 1000
    windows = {w["key"]: w for w in overview["windows"]}
    assert list(windows) == ["last_24h", "last_7d", "last_30d"]

    day = windows["last_24h"]
    assert day["total_requests"] == 2_000
    assert day["server_errors"] == 4
    assert day["status"] == "met"
    assert day["availability_pct"] == 99.8
    assert day["avg_latency_ms"] == 200.0
    assert day["bucket_count"] == 1
    assert day["window_hours"] == 24

    week = windows["last_7d"]
    assert week["total_requests"] == 3_000
    assert week["status"] == "met"

    month = windows["last_30d"]
    assert month["total_requests"] == 4_000
    assert month["server_errors"] == 104
    assert month["status"] == "breached"
    # The no-sample bucket adds counts but no latency sample.
    assert month["latency_sample_count"] == 3_000

    notes = " ".join(overview["notes"])
    assert "not an external uptime probe" in notes
    assert "never 100%" in notes


async def test_overview_with_no_buckets_reports_no_data():
    overview = await slo_overview(
        _SqliteBackedSession(), now=NOW, env={"ORAONE_LATENCY_ALERT_THRESHOLD_MS": "0"}
    )
    assert overview["targets"]["latency_threshold_ms"] is None
    for window in overview["windows"]:
        assert window["status"] == "no_data"
        assert window["availability_pct"] is None
        assert window["latency_status"] == "disabled"


def test_slo_route_is_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    matches = [
        r
        for r in router.routes
        if getattr(r, "path", "") == "/api/super-admin/slo" and "GET" in r.methods
    ]
    assert len(matches) == 1
    calls = [d.call for d in matches[0].dependant.dependencies]
    assert get_platform_admin in calls


async def test_slo_route_audits_the_read():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import get_slo
    from app.database.models.user import UserRole
    from app.services import audit as audit_service

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    # The route reads against the real clock, so bucket near real now.
    recent = RequestHourlyBucket(
        bucket_start=datetime.now(timezone.utc).replace(
            minute=0, second=0, microsecond=0
        ),
        total_requests=100,
        server_errors=0,
        latency_sample_count=100,
        latency_total_ms=10_000,
        latency_max_ms=500,
    )
    session = _SqliteBackedSession([recent])
    audit_service._PENDING.clear()

    result = await get_slo(admin=admin, db=session)

    assert result["windows"][0]["status"] == "met"
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["action"] == "read"
    assert records[0]["resource"] == "platform_slo_overview"
    assert records[0]["user_id"] == str(ADMIN_ID)


def test_slo_route_requires_authentication():
    import server
    from fastapi.testclient import TestClient

    client = TestClient(server.app, raise_server_exceptions=False)
    response = client.get("/api/super-admin/slo")
    assert response.status_code == 401
