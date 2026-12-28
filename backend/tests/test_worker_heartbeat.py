"""Worker heartbeat: honest alive / stale / never-seen reporting.

Covers the upsert (one row per process identity, count increments,
pid-reuse start time refresh, week-old prune), the pure summary states
with ages, the defensive read (a failed query is unknown, never
operational), the infrastructure row mapping, and the migration/RLS
classification pinned as data. Database behaviour uses the in-memory
fake-session pattern of the other platform suites.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.database.models.operations import WorkerHeartbeat
from app.services.worker_heartbeat import (
    HEARTBEAT_INTERVAL_SECONDS,
    STALE_AFTER_SECONDS,
    record_heartbeat,
    summarise_heartbeats,
    worker_status_summary,
)

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 28, 22, 30, tzinfo=timezone.utc)


class _FakeSession:
    """In-memory session resolving heartbeat selects by bound params."""

    def __init__(self):
        self.rows: list[WorkerHeartbeat] = []
        self.info: dict = {}
        self.deleted_before: list[datetime] = []

    def add(self, row):
        if row.id is None:
            row.id = uuid.uuid4()
        self.rows.append(row)

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        for row in self.rows:
            if (
                row.worker_name in values
                and row.hostname in values
                and row.pid in values
            ):
                return row
        return None

    async def scalars(self, _stmt):
        rows = sorted(self.rows, key=lambda r: r.last_seen_at, reverse=True)
        return SimpleNamespace(all=lambda: rows)

    async def execute(self, stmt):
        # The prune delete: bound param is the cutoff timestamp.
        values = [v for v in stmt.compile().params.values() if isinstance(v, datetime)]
        if values:
            cutoff = values[0]
            self.deleted_before.append(cutoff)
            self.rows = [r for r in self.rows if r.last_seen_at >= cutoff]
        return SimpleNamespace()

    async def flush(self):
        return None


def _row(*, pid=4242, age_seconds=10, hostname="worker-host", version="1.0.0"):
    return WorkerHeartbeat(
        id=uuid.uuid4(),
        worker_name="background-worker",
        hostname=hostname,
        pid=pid,
        version=version,
        started_at=NOW - timedelta(hours=2),
        last_seen_at=NOW - timedelta(seconds=age_seconds),
        heartbeat_count=7,
    )


# --------------------------------------------------------------------------- #
# Summary states
# --------------------------------------------------------------------------- #
def test_never_seen_is_unknown_not_operational():
    result = summarise_heartbeats([], now=NOW)
    assert result["status"] == "never_seen"
    assert result["alive_count"] == 0
    assert result["last_seen_at"] is None
    assert result["last_seen_age_seconds"] is None
    assert result["workers"] == []
    assert "unknown, not operational" in result["note"]


def test_recent_heartbeat_is_alive_with_age():
    result = summarise_heartbeats([_row(age_seconds=12)], now=NOW)
    assert result["status"] == "alive"
    assert result["alive_count"] == 1
    assert result["stale_count"] == 0
    assert result["last_seen_age_seconds"] == 12.0
    worker = result["workers"][0]
    assert worker["state"] == "alive"
    assert worker["hostname"] == "worker-host"
    assert worker["pid"] == 4242
    assert worker["version"] == "1.0.0"
    assert worker["heartbeat_count"] == 7


def test_old_heartbeat_is_stale_never_alive():
    result = summarise_heartbeats(
        [_row(age_seconds=STALE_AFTER_SECONDS + 600)], now=NOW
    )
    assert result["status"] == "stale"
    assert result["alive_count"] == 0
    assert result["stale_count"] == 1
    assert result["workers"][0]["state"] == "stale"
    assert "not running" in result["note"]


def test_staleness_boundary_is_three_missed_writes():
    assert STALE_AFTER_SECONDS == 3 * HEARTBEAT_INTERVAL_SECONDS
    at_limit = summarise_heartbeats([_row(age_seconds=STALE_AFTER_SECONDS)], now=NOW)
    assert at_limit["status"] == "alive"
    past = summarise_heartbeats([_row(age_seconds=STALE_AFTER_SECONDS + 1)], now=NOW)
    assert past["status"] == "stale"


def test_mixed_workers_report_alive_with_stale_listed():
    rows = [_row(pid=1, age_seconds=5), _row(pid=2, age_seconds=3600)]
    result = summarise_heartbeats(rows, now=NOW)
    assert result["status"] == "alive"
    assert result["alive_count"] == 1
    assert result["stale_count"] == 1
    # Most recent first.
    assert [w["pid"] for w in result["workers"]] == [1, 2]


def test_future_heartbeat_age_never_negative():
    result = summarise_heartbeats([_row(age_seconds=-30)], now=NOW)
    assert result["workers"][0]["age_seconds"] == 0.0
    assert result["status"] == "alive"


# --------------------------------------------------------------------------- #
# Recording
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_record_heartbeat_inserts_then_updates_same_identity():
    session = _FakeSession()
    started = NOW - timedelta(minutes=5)
    row = await record_heartbeat(
        session,
        hostname="worker-host",
        pid=4242,
        version="1.0.0",
        started_at=started,
        now=NOW,
    )
    assert len(session.rows) == 1
    assert row.heartbeat_count == 1
    assert row.last_seen_at == NOW

    later = NOW + timedelta(seconds=HEARTBEAT_INTERVAL_SECONDS)
    again = await record_heartbeat(
        session,
        hostname="worker-host",
        pid=4242,
        version="1.0.1",
        started_at=started,
        now=later,
    )
    assert again is row
    assert len(session.rows) == 1
    assert row.heartbeat_count == 2
    assert row.last_seen_at == later
    assert row.version == "1.0.1"


@pytest.mark.asyncio
async def test_record_heartbeat_new_pid_is_new_row_and_prunes_week_old():
    session = _FakeSession()
    session.rows.append(_row(pid=111, age_seconds=8 * 24 * 3600))
    session.rows.append(_row(pid=222, age_seconds=3600))
    await record_heartbeat(
        session,
        hostname="worker-host",
        pid=333,
        version="1.0.0",
        started_at=NOW,
        now=NOW,
    )
    pids = sorted(r.pid for r in session.rows)
    # Week-old row pruned; hour-old row kept (honest stale); new row added.
    assert pids == [222, 333]
    assert session.deleted_before == [NOW - timedelta(days=7)]


@pytest.mark.asyncio
async def test_worker_status_summary_reads_rows():
    session = _FakeSession()
    session.rows.append(_row(age_seconds=20))
    result = await worker_status_summary(session, now=NOW)
    assert result["status"] == "alive"
    assert result["workers"][0]["age_seconds"] == 20.0


@pytest.mark.asyncio
async def test_worker_status_summary_failure_is_unknown():
    class _BrokenSession:
        async def scalars(self, _stmt):
            raise RuntimeError("table missing")

    result = await worker_status_summary(_BrokenSession(), now=NOW)
    assert result["status"] == "never_seen"
    assert "could not be read" in result["note"]
    assert "operational" not in result["status"]


# --------------------------------------------------------------------------- #
# Infrastructure mapping + migration pinning
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_infrastructure_worker_row_uses_heartbeat(monkeypatch):
    from app.services.platform_admin import operations as operations_mod

    monkeypatch.delenv("REDIS_URL", raising=False)

    class _Session(_FakeSession):
        async def execute(self, stmt):
            if "worker_heartbeats" in str(stmt) and "DELETE" in str(stmt).upper():
                return await super().execute(stmt)
            return SimpleNamespace(all=lambda: [[1]], scalar=lambda: 1)

    session = _Session()
    # No heartbeat yet: unknown, with the honest detail.
    result = await operations_mod.infrastructure(session)
    worker_row = next(
        s for s in result["services"] if s["name"] == "Background workers"
    )
    assert worker_row["status"] == "unknown"
    assert "No worker heartbeat" in worker_row["detail"]
    assert result["worker"]["status"] == "never_seen"

    # Fresh heartbeat (real clock: infrastructure uses its own now).
    fresh = _row(age_seconds=0)
    fresh.last_seen_at = datetime.now(timezone.utc)
    session.rows.append(fresh)
    result = await operations_mod.infrastructure(session)
    worker_row = next(
        s for s in result["services"] if s["name"] == "Background workers"
    )
    assert worker_row["status"] == "operational"
    assert "Heartbeat" in worker_row["detail"]
    assert result["worker"]["status"] == "alive"

    # Stale heartbeat: reported stale, counted, never operational.
    fresh.last_seen_at = datetime.now(timezone.utc) - timedelta(hours=1)
    result = await operations_mod.infrastructure(session)
    worker_row = next(
        s for s in result["services"] if s["name"] == "Background workers"
    )
    assert worker_row["status"] == "stale"
    assert result["summary"]["stale"] == 1
    assert result["worker"]["status"] == "stale"


def test_migration_0092_chains_after_0091_and_is_service_only():
    path = BACKEND / "alembic" / "versions" / "20261228_0092_worker_heartbeats.py"
    spec = importlib.util.spec_from_file_location("mig0092", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0092_worker_heartbeats"
    assert module.down_revision == "0091_request_hourly_buckets"
    assert module.GLOBAL_TABLES == ("worker_heartbeats",)
    assert module.SERVICE_ONLY_TABLES == ("worker_heartbeats",)
    source = path.read_text()
    assert "ENABLE ROW LEVEL SECURITY" in source
    assert "FORCE ROW LEVEL SECURITY" in source
    assert "GRANT SELECT, INSERT, UPDATE, DELETE" in source
    assert "TO oraone_app" in source
    assert "app.bypass_rls" in source
