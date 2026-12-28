"""Backup status records: host-recorded backup / restore-drill outcomes.

Covers payload validation (labels are never paths, failures carry codes
not messages, no future-dated freshness), idempotent recording, the
honest never-recorded / stale / failed console summary, and the
fail-closed recording-token authentication. Database behaviour uses
the in-memory fake-session pattern of the other platform suites; the
migration and RLS classification are pinned as data.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.database.models.operations import BackupStatusRecord
from app.services.platform_admin.backup_records import (
    BACKUP_STATUS_TOKEN_ENV,
    BackupRecordError,
    backup_record_summary,
    record_backup_status,
    validate_payload,
    verify_recording_token,
)

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
TOKEN = "test-recording-token-0123456789abcdef"


class _FakeSession:
    """In-memory session resolving backup-record selects by bound params."""

    def __init__(self):
        self.rows: list[BackupStatusRecord] = []
        self.info: dict = {}
        self.commits = 0
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    def add(self, row):
        if row.id is None:
            row.id = uuid.uuid4()
        if row.created_at is None:
            row.created_at = NOW
        if row.updated_at is None:
            row.updated_at = NOW
        self.rows.append(row)

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        if "WHERE backup_status_records.idempotency_key" in str(stmt):
            for row in self.rows:
                if row.idempotency_key and row.idempotency_key in values:
                    return row
            return None
        kinds = [v for v in values if v in ("backup", "restore_drill")]
        statuses = [v for v in values if v in ("succeeded", "failed")]
        matches = [
            row
            for row in self.rows
            if (not kinds or row.kind in kinds)
            and (not statuses or row.status in statuses)
        ]
        if not matches:
            return None
        return max(matches, key=lambda r: (r.occurred_at, r.created_at))

    async def scalars(self, _stmt):
        rows = sorted(
            self.rows, key=lambda r: (r.occurred_at, r.created_at), reverse=True
        )
        return SimpleNamespace(all=lambda: rows)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        return None

    async def refresh(self, _row):
        return None


def _payload(**overrides):
    payload = {
        "kind": "backup",
        "status": "succeeded",
        "mode": "scheduled",
        "occurred_at": (NOW - timedelta(hours=2)).isoformat(),
        "size_bytes": 123456,
        "location_label": "host backup directory",
        "idempotency_key": "backup-scheduled-20261228T100000Z",
    }
    payload.update(overrides)
    return payload


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def test_validate_payload_normalises():
    values = validate_payload(_payload(), now=NOW)
    assert values["kind"] == "backup"
    assert values["occurred_at"] == NOW - timedelta(hours=2)
    assert values["location_label"] == "host backup directory"


@pytest.mark.parametrize(
    "overrides",
    [
        {"kind": "snapshot"},
        {"status": "ok"},
        {"mode": "hourly"},
        {"occurred_at": (NOW + timedelta(hours=2)).isoformat()},
        {"occurred_at": "2026-12-28T10:00:00"},  # no timezone
        {"occurred_at": "not-a-time"},
        {"size_bytes": -1},
        {"size_bytes": 0},  # succeeded backup cannot be zero bytes
        {"location_label": "/var/backups/oraone"},
        {"location_label": "https://example.invalid/backups"},
        {"error_code": "pg_dump failed at /srv/app"},
        {"error_code": "disk_full"},  # succeeded runs carry no error code
        {"alembic_revision": "0090; DROP TABLE users"},
        {"idempotency_key": "key with spaces"},
    ],
)
def test_validate_payload_refuses_unsafe_or_fake_records(overrides):
    with pytest.raises(BackupRecordError):
        validate_payload(_payload(**overrides), now=NOW)


def test_validate_payload_drill_defaults_mode():
    values = validate_payload(
        {"kind": "restore_drill", "status": "failed", "error_code": "pg_restore"},
        now=NOW,
    )
    assert values["mode"] == "restore_drill"
    assert values["occurred_at"] == NOW


# --------------------------------------------------------------------------- #
# Recording + summary
# --------------------------------------------------------------------------- #
async def test_record_then_summary_ok_and_idempotent_retry():
    session = _FakeSession()
    row, created = await record_backup_status(
        session, _payload(), source="host", now=NOW
    )
    assert created is True
    assert row.source == "host"

    again, created_again = await record_backup_status(
        session, _payload(), source="host", now=NOW
    )
    assert created_again is False
    assert again.id == row.id
    assert len(session.rows) == 1

    summary = await backup_record_summary(session, now=NOW)
    assert summary["record_status"] == "ok"
    assert summary["backup_stale"] is False
    assert summary["last_success_age_hours"] == 2.0
    assert summary["last_successful_backup"]["size_bytes"] == 123456
    # No drill recorded yet: explicit warning, never implied proof.
    assert summary["drill_stale"] is True
    assert any("restore drill" in w for w in summary["warnings"])


async def test_summary_never_recorded_is_unknown_not_success():
    summary = await backup_record_summary(_FakeSession(), now=NOW)
    assert summary["record_status"] == "never_recorded"
    assert summary["last_backup"] is None
    assert summary["last_success_age_hours"] is None
    assert summary["backup_stale"] is None
    assert any("unknown, not successful" in w for w in summary["warnings"])


async def test_summary_stale_backup_and_drill_warn():
    session = _FakeSession()
    await record_backup_status(
        session,
        _payload(
            occurred_at=(NOW - timedelta(hours=72)).isoformat(),
            idempotency_key="backup-old",
        ),
        source="host",
        now=NOW,
    )
    await record_backup_status(
        session,
        {
            "kind": "restore_drill",
            "status": "succeeded",
            "occurred_at": (NOW - timedelta(days=60)).isoformat(),
            "alembic_revision": "0090_backup_status_records",
            "idempotency_key": "drill-old",
        },
        source="host",
        now=NOW,
    )
    summary = await backup_record_summary(session, now=NOW)
    assert summary["record_status"] == "stale"
    assert summary["backup_stale"] is True
    assert summary["drill_stale"] is True
    assert summary["last_drill_age_days"] == 60.0
    assert len(summary["warnings"]) == 2


async def test_summary_latest_failure_wins_over_older_success():
    session = _FakeSession()
    await record_backup_status(session, _payload(), source="host", now=NOW)
    await record_backup_status(
        session,
        _payload(
            status="failed",
            size_bytes=None,
            error_code="post_command_failed",
            occurred_at=(NOW - timedelta(hours=1)).isoformat(),
            idempotency_key="backup-failed-later",
        ),
        source="host",
        now=NOW,
    )
    summary = await backup_record_summary(session, now=NOW)
    assert summary["record_status"] == "failed"
    assert summary["last_backup"]["error_code"] == "post_command_failed"
    assert summary["last_success_age_hours"] == 2.0


async def test_summary_query_failure_is_unknown():
    class _BrokenSession:
        async def scalar(self, _stmt):
            raise RuntimeError("db down")

    summary = await backup_record_summary(_BrokenSession(), now=NOW)
    assert summary["record_status"] == "unknown"
    assert summary["last_backup"] is None


# --------------------------------------------------------------------------- #
# Recording-token authentication (fail closed)
# --------------------------------------------------------------------------- #
def test_verify_token_fails_closed_when_unconfigured(monkeypatch):
    monkeypatch.delenv(BACKUP_STATUS_TOKEN_ENV, raising=False)
    assert verify_recording_token(TOKEN) == "not_configured"
    monkeypatch.setenv(BACKUP_STATUS_TOKEN_ENV, "short")
    assert verify_recording_token("short") == "not_configured"


def test_verify_token_refuses_wrong_and_accepts_right(monkeypatch):
    monkeypatch.setenv(BACKUP_STATUS_TOKEN_ENV, TOKEN)
    assert verify_recording_token(None) == "refused"
    assert verify_recording_token("wrong-token-0123456789abcdefghij") == "refused"
    assert verify_recording_token(TOKEN) == "ok"


async def test_recording_dependency_refuses_without_configuration(monkeypatch):
    from app.api.super_admin.deps import require_backup_recording_token

    monkeypatch.delenv(BACKUP_STATUS_TOKEN_ENV, raising=False)
    with pytest.raises(HTTPException) as exc:
        await require_backup_recording_token(
            x_oraone_backup_token=TOKEN, session=_FakeSession()
        )
    assert exc.value.status_code == 503


async def test_recording_dependency_refuses_wrong_token(monkeypatch):
    from app.api.super_admin.deps import require_backup_recording_token

    monkeypatch.setenv(BACKUP_STATUS_TOKEN_ENV, TOKEN)
    with pytest.raises(HTTPException) as exc:
        await require_backup_recording_token(
            x_oraone_backup_token="nope", session=_FakeSession()
        )
    assert exc.value.status_code == 401


async def test_recording_dependency_accepts_and_stamps_service(monkeypatch):
    from app.api.super_admin.deps import require_backup_recording_token
    from app.database.rls import SESSION_INFO_KEY

    monkeypatch.setenv(BACKUP_STATUS_TOKEN_ENV, TOKEN)
    session = _FakeSession()
    await require_backup_recording_token(x_oraone_backup_token=TOKEN, session=session)
    assert session.info[SESSION_INFO_KEY].service_bypass is True


# --------------------------------------------------------------------------- #
# Routes + migration shape
# --------------------------------------------------------------------------- #
def test_backup_status_routes_are_gated():
    from app.api.super_admin.deps import (
        get_platform_admin,
        require_backup_recording_token,
    )
    from app.api.super_admin.operations import internal_router, router

    def deps(router_, path, method):
        matches = [
            r
            for r in router_.routes
            if getattr(r, "path", "") == path and method in r.methods
        ]
        assert len(matches) == 1, (path, method)
        return [d.call for d in matches[0].dependant.dependencies]

    assert get_platform_admin in deps(router, "/api/super-admin/backup-status", "GET")
    assert get_platform_admin in deps(router, "/api/super-admin/backup-status", "POST")
    assert require_backup_recording_token in deps(
        internal_router, "/api/internal/backup-status", "POST"
    )


def test_migration_0090_shape():
    path = BACKEND / "alembic" / "versions" / "20261228_0090_backup_status_records.py"
    spec = importlib.util.spec_from_file_location("migration_0090", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0090_backup_status_records"
    assert module.down_revision == "0089_inbound_call_usage"
    assert module.GLOBAL_TABLES == ("backup_status_records",)
    assert module.SERVICE_ONLY_TABLES == ("backup_status_records",)
    source = path.read_text(encoding="utf-8")
    assert "ENABLE ROW LEVEL SECURITY" in source
    assert "FORCE ROW LEVEL SECURITY" in source
    assert "GRANT SELECT, INSERT, UPDATE, DELETE" in source
    assert "TO oraone_app" in source
