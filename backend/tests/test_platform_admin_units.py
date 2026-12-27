"""Unit tests for the pure helpers in ``app.services.platform_admin``.

The package is a directory, not a single module. Its database-backed
functions (overview, customers, billing, operations, records, resources,
flag reads/writes) are covered through the super-admin API suites; this
file covers only the deterministic helpers that need no database:

- ``secrets._mask`` / ``secrets_inventory`` / ``_SECRET_CATALOG``
- ``common._now`` / ``_enum_val`` / ``_platform_health`` / ``_host_metrics``
  and the defensive ``_count`` / ``_mrr_cents`` wrappers (fake session)
- ``overview._label_for`` / ``_ACTIVITY_LABELS``
- ``flags._DEFAULT_FLAGS`` catalogue integrity

Masking is security-sensitive and must fail closed: a short value must
reveal none of its characters, and a long value at most its last four.
That matches the house standard in ``app.core.config_registry``
(``mask_secret`` shows no tail below 12 characters). Every credential
below is a labelled fake fixture, never a real value.
"""

from __future__ import annotations

import enum
import re
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services.platform_admin import common
from app.services.platform_admin.common import (
    _count,
    _enum_val,
    _host_metrics,
    _mrr_cents,
    _now,
    _platform_health,
)
from app.services.platform_admin.flags import _DEFAULT_FLAGS
from app.services.platform_admin.overview import _ACTIVITY_LABELS, _label_for
from app.services.platform_admin.secrets import (
    _SECRET_CATALOG,
    _mask,
    secrets_inventory,
)

BULLET = "•"


# --------------------------------------------------------------------------- #
# _mask: fail closed, never leak                                              #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("value", ["", None])
def test_mask_empty_value_reveals_nothing(value):
    assert _mask(value) == ""


@pytest.mark.parametrize("length", range(1, 12))
def test_mask_short_value_reveals_no_characters(length):
    # Distinct characters so any leaked character is detectable. Below the
    # 12-character floor, showing a 4-character tail would expose most (or
    # all but one character) of a short secret.
    value = "abcdefghijk"[:length]
    masked = _mask(value)
    assert masked == BULLET * 8
    assert not any(char in masked for char in value)
    assert value not in masked


def test_mask_at_floor_shows_only_last_four():
    value = "abcdefghijkl"  # exactly 12 characters
    masked = _mask(value)
    assert masked == BULLET * 8 + "ijkl"
    assert not any(char in masked for char in value[:8])


@pytest.mark.parametrize(
    "value",
    [
        "FAKE-TEST-ONLY-token-0123456789wxyz",
        "fake-user@example.test",
        "postgres://fake-user:FAKE-TEST-PASSWORD@db.example.test:5432/app",
        "FAKE TEST ONLY signing material 9876",
    ],
)
def test_mask_long_value_shows_at_most_last_four(value):
    masked = _mask(value)
    assert masked == BULLET * 8 + value[-4:]
    assert len(masked) == 12
    assert value not in masked
    # No 5-character window from before the tail may survive masking.
    for start in range(len(value) - 8):
        assert value[start : start + 5] not in masked


def test_mask_unicode_value_uses_character_tail():
    value = "FAKE-TEST-ONLY-秘密鍵abcd"
    assert _mask(value) == BULLET * 8 + "abcd"
    assert "秘密鍵" not in _mask(value)


def test_mask_short_whitespace_is_not_returned_verbatim():
    assert _mask("    ") == BULLET * 8


# --------------------------------------------------------------------------- #
# secrets_inventory: masked, read-only, no plaintext anywhere                 #
# --------------------------------------------------------------------------- #
def _clear_catalog_env(monkeypatch):
    for key, _category, _label in _SECRET_CATALOG:
        monkeypatch.delenv(key, raising=False)


def test_secrets_inventory_unset_entries_are_empty_and_read_only(monkeypatch):
    _clear_catalog_env(monkeypatch)
    result = secrets_inventory()
    assert result["editable"] is False
    assert "plaintext is never returned" in result["note"]
    assert [item["key"] for item in result["items"]] == [
        key for key, _category, _label in _SECRET_CATALOG
    ]
    for item in result["items"]:
        assert item["is_set"] is False
        assert item["masked"] is None
        assert item["length"] == 0
        assert item["label"]
        assert item["category"]


def test_secrets_inventory_never_contains_plaintext(monkeypatch):
    _clear_catalog_env(monkeypatch)
    long_fake = "FAKE-TEST-ONLY-long-value-2468"
    short_fake = "FAKE1234"  # 8 characters: below the tail floor
    monkeypatch.setenv("OPENROUTER_API_KEY", long_fake)
    monkeypatch.setenv("SMTP_PASSWORD", short_fake)
    result = secrets_inventory()
    rendered = repr(result)
    assert long_fake not in rendered
    assert short_fake not in rendered
    by_key = {item["key"]: item for item in result["items"]}
    assert by_key["OPENROUTER_API_KEY"]["is_set"] is True
    assert by_key["OPENROUTER_API_KEY"]["masked"] == BULLET * 8 + "2468"
    assert by_key["OPENROUTER_API_KEY"]["length"] == len(long_fake)
    # A short configured value reveals none of its characters.
    assert by_key["SMTP_PASSWORD"]["is_set"] is True
    assert by_key["SMTP_PASSWORD"]["masked"] == BULLET * 8
    assert not any(char in by_key["SMTP_PASSWORD"]["masked"] for char in short_fake)


def test_secret_catalogue_keys_are_unique_env_names():
    keys = [key for key, _category, _label in _SECRET_CATALOG]
    assert len(keys) == len(set(keys))
    for key, category, label in _SECRET_CATALOG:
        assert re.fullmatch(r"[A-Z][A-Z0-9_]*", key)
        assert category
        assert label


# --------------------------------------------------------------------------- #
# common helpers                                                              #
# --------------------------------------------------------------------------- #
def test_now_is_timezone_aware_utc():
    before = datetime.now(timezone.utc)
    value = _now()
    after = datetime.now(timezone.utc)
    assert value.tzinfo is timezone.utc
    assert before <= value <= after


class _Cycle(enum.Enum):
    monthly = "monthly"
    yearly = "yearly"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (_Cycle.yearly, "yearly"),
        ("active", "active"),
        (0, 0),
        (False, False),
        (None, None),
    ],
)
def test_enum_val_unwraps_enum_and_passes_plain_values_through(value, expected):
    assert _enum_val(value) is expected


def test_enum_val_returns_same_object_for_plain_containers():
    value = ["active"]
    assert _enum_val(value) is value
    assert _enum_val(SimpleNamespace(value="trialing")) == "trialing"


@pytest.mark.parametrize(
    ("error_rate", "status"),
    [
        (0.0, "operational"),
        (0.99, "operational"),
        (1.0, "watch"),
        (4.99, "watch"),
        (5.0, "degraded"),
        (100.0, "degraded"),
    ],
)
def test_platform_health_thresholds(error_rate, status):
    assert _platform_health(error_rate) == {
        "status": status,
        "error_rate": error_rate,
    }


def test_host_metrics_without_psutil_reports_unavailable(monkeypatch):
    monkeypatch.setattr(common, "_HAS_PSUTIL", False)
    assert _host_metrics() == {
        "cpu": None,
        "ram": None,
        "disk": None,
        "source": "unavailable",
    }


def test_host_metrics_rounds_psutil_percentages(monkeypatch):
    fake_psutil = SimpleNamespace(
        cpu_percent=lambda interval=None: 12.34,
        virtual_memory=lambda: SimpleNamespace(percent=56.78),
        disk_usage=lambda path: SimpleNamespace(percent=90.04),
    )
    monkeypatch.setattr(common, "_HAS_PSUTIL", True)
    monkeypatch.setattr(common, "psutil", fake_psutil)
    assert _host_metrics() == {
        "cpu": 12.3,
        "ram": 56.8,
        "disk": 90.0,
        "source": "psutil",
    }


def test_host_metrics_psutil_failure_reports_error_not_fake_values(monkeypatch):
    def _boom():
        raise RuntimeError("fake host metrics failure")

    monkeypatch.setattr(common, "_HAS_PSUTIL", True)
    monkeypatch.setattr(common, "psutil", SimpleNamespace(virtual_memory=_boom))
    assert _host_metrics() == {
        "cpu": None,
        "ram": None,
        "disk": None,
        "source": "error",
    }


class _ScalarSession:
    def __init__(self, value=None, error=None):
        self._value = value
        self._error = error

    async def scalar(self, _stmt):
        if self._error is not None:
            raise self._error
        return self._value


@pytest.mark.parametrize(("value", "expected"), [(7, 7), (0, 0), (None, 0)])
async def test_count_coerces_scalar_to_int(value, expected):
    assert await _count(_ScalarSession(value), object()) == expected


async def test_count_failure_degrades_to_zero():
    session = _ScalarSession(error=RuntimeError("fake count failure"))
    assert await _count(session, object()) == 0


class _RowsSession:
    def __init__(self, rows=None, error=None):
        self._rows = rows or []
        self._error = error

    async def execute(self, _stmt):
        if self._error is not None:
            raise self._error
        return SimpleNamespace(all=lambda: self._rows)


async def test_mrr_cents_monthly_yearly_and_missing_prices():
    rows = [
        (1000, 12000, "monthly"),  # monthly price
        (500, 11999, _Cycle.yearly),  # yearly price, integer-divided by 12
        (None, None, "monthly"),  # missing price contributes nothing
        (300, 0, "yearly"),  # no yearly price falls back to monthly
    ]
    assert await _mrr_cents(_RowsSession(rows)) == 1000 + 999 + 0 + 300


async def test_mrr_cents_failure_degrades_to_zero():
    session = _RowsSession(error=RuntimeError("fake mrr failure"))
    assert await _mrr_cents(session) == 0


# --------------------------------------------------------------------------- #
# Activity labels and flag catalogue                                          #
# --------------------------------------------------------------------------- #
def test_label_for_known_activity_pairs():
    for (action, resource), label in _ACTIVITY_LABELS.items():
        assert _label_for(action, resource) == label
    assert _label_for("create", "api_key") == "API key created"


@pytest.mark.parametrize(
    ("action", "resource", "expected"),
    [
        ("delete", "knowledge_base", "Delete knowledge base"),
        ("export", "billing_report", "Export billing report"),
        ("CREATE", "agent", "Create agent"),  # lookup is case-sensitive
        ("update", "agent", "Update agent"),  # known resource, unknown pair
    ],
)
def test_label_for_unknown_pair_falls_back_to_readable_text(action, resource, expected):
    assert _label_for(action, resource) == expected


def test_default_flag_catalogue_is_unique_and_complete():
    keys = [key for key, _label, _description in _DEFAULT_FLAGS]
    assert len(keys) == len(set(keys))
    for key, label, description in _DEFAULT_FLAGS:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", key)
        assert label
        assert description.endswith(".")
