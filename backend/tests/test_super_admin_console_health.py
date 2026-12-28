"""Super Admin console-health snapshot: honest figures, never fabricated.

Covers the pure helpers (error-rate target maths, process counters,
backup visibility) and that the endpoint is registered behind the
platform-admin dependency. Database-backed aggregation follows the same
defensive pattern as the rest of ``platform_admin`` and is exercised
through the super-admin API suites.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.services.platform_admin.console import (
    ERROR_RATE_TARGET_PCT,
    backup_status,
    error_rate_pct,
    process_request_metrics,
)


@pytest.mark.parametrize(
    ("errors", "total", "expected"),
    [(0, 0, None), (5, 0, None), (0, 100, 0.0), (1, 1000, 0.1), (1, 100, 1.0)],
)
def test_error_rate_pct_never_invents_a_zero(errors, total, expected):
    assert error_rate_pct(errors, total) == expected


def test_process_metrics_empty_snapshot_is_no_data_not_zero():
    result = process_request_metrics({"counters": {}, "histograms": {}})
    assert result["requests_observed"] == 0
    assert result["error_rate_pct"] is None
    assert result["within_target"] is None
    assert result["error_rate_target_pct"] == ERROR_RATE_TARGET_PCT == 0.5
    assert "resets on restart" in result["scope"]


def test_process_metrics_computes_rate_against_target():
    snapshot = {
        "counters": {
            "http_requests_total": [
                {"labels": {"status_class": "2xx"}, "value": 1996},
                {"labels": {"status_class": "4xx"}, "value": 3},
                {"labels": {"status_class": "5xx"}, "value": 1},
            ]
        },
        "histograms": {"http_request_duration_ms": {"count": 2000, "avg": 12.5}},
    }
    result = process_request_metrics(snapshot)
    assert result["requests_observed"] == 2000
    assert result["server_errors_observed"] == 1
    assert result["error_rate_pct"] == 0.05
    assert result["within_target"] is True
    assert result["avg_duration_ms"] == 12.5


def test_process_metrics_above_target_is_flagged():
    snapshot = {
        "counters": {
            "http_requests_total": [
                {"labels": {"status_class": "2xx"}, "value": 99},
                {"labels": {"status_class": "5xx"}, "value": 1},
            ]
        },
        "histograms": {},
    }
    result = process_request_metrics(snapshot)
    assert result["error_rate_pct"] == 1.0
    assert result["within_target"] is False


def test_backup_status_not_configured_is_honest():
    result = backup_status(None)
    assert result["status"] == "not_configured"
    assert result["backup_count"] is None
    assert result["latest_backup_at"] is None


def test_backup_status_unreadable_dir_never_leaks_path(tmp_path):
    missing = str(tmp_path / "does-not-exist")
    result = backup_status(missing)
    assert result["status"] == "not_visible"
    assert missing not in repr(result)


def test_backup_status_empty_and_present(tmp_path):
    assert backup_status(str(tmp_path))["status"] == "none_found"
    backup = tmp_path / "oraone-backup-20261228.tar.gz.enc"
    backup.write_bytes(b"encrypted-fixture")
    (tmp_path / "unrelated.txt").write_text("ignore me")
    two_hours_ago = time.time() - 2 * 3600
    os.utime(backup, (two_hours_ago, two_hours_ago))
    now = datetime.now(timezone.utc)
    result = backup_status(str(tmp_path), now=now)
    assert result["status"] == "present"
    assert result["backup_count"] == 1
    assert result["latest_age_hours"] == pytest.approx(2.0, abs=0.05)
    assert str(tmp_path) not in repr(result)


def test_console_health_route_is_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    matches = [
        r
        for r in router.routes
        if getattr(r, "path", "") == "/api/super-admin/console-health"
    ]
    assert len(matches) == 1
    dependencies = [d.call for d in matches[0].dependant.dependencies]
    assert get_platform_admin in dependencies


def test_backup_age_uses_reference_time(tmp_path):
    backup = tmp_path / "oraone-backup-old.enc"
    backup.write_bytes(b"x")
    old = datetime.now(timezone.utc) - timedelta(days=3)
    os.utime(backup, (old.timestamp(), old.timestamp()))
    result = backup_status(str(tmp_path), now=old + timedelta(days=3))
    assert result["latest_age_hours"] == pytest.approx(72.0, abs=0.05)
