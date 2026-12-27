"""Unit tests for the pure helpers in ``app.services.platform_assistant``.

The DB-backed entry points (universal search, copilot, report) are not
exercised here; these tests pin the deterministic logic they rely on:
search-id parsing, model-reply JSON extraction (which must fail closed to
the offline fallback), the fallback answer built from a platform snapshot,
and report CSV formatting.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from app.services.platform_assistant import (
    REPORT_PERIODS,
    SEARCH_TYPES,
    _copilot_fallback,
    _extract_json,
    _iso,
    _maybe_uuid,
    _now,
    _report_csv,
)

_CANONICAL = "123e4567-e89b-12d3-a456-426614174000"


# ── _maybe_uuid (universal-search conversation lookup gate) ─────────────────


@pytest.mark.parametrize(
    "raw",
    [
        _CANONICAL,
        _CANONICAL.upper(),
        f"  {_CANONICAL}  ",
        f"{{{_CANONICAL}}}",
        _CANONICAL.replace("-", ""),
        f"urn:uuid:{_CANONICAL}",
    ],
)
def test_maybe_uuid_accepts_uuid_spellings(raw: str) -> None:
    assert _maybe_uuid(raw) == uuid.UUID(_CANONICAL)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "not-an-id",
        "123e4567-e89b-12d3-a456",  # truncated
        "123e4567-e89b-12d3-a456-42661417400g",  # non-hex digit
        "operator@example.com",
        None,
        42,
    ],
)
def test_maybe_uuid_rejects_non_uuid_input(raw) -> None:
    assert _maybe_uuid(raw) is None  # type: ignore[arg-type]


# ── _iso / _now ─────────────────────────────────────────────────────────────


def test_iso_none_and_datetimes() -> None:
    assert _iso(None) is None
    aware = datetime(2026, 12, 26, 18, 10, 5, tzinfo=timezone.utc)
    assert _iso(aware) == "2026-12-26T18:10:05+00:00"
    naive = datetime(2026, 12, 26, 18, 10, 5, 123456)
    assert _iso(naive) == "2026-12-26T18:10:05.123456"


def test_now_is_utc_aware_and_current() -> None:
    before = datetime.now(timezone.utc)
    value = _now()
    after = datetime.now(timezone.utc)
    assert value.tzinfo is timezone.utc
    assert before <= value <= after


# ── _extract_json (model reply parsing; failure means offline fallback) ─────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"answer": "ok"}', {"answer": "ok"}),
        (
            '```json\n{"answer": "ok", "highlights": ["a"], "follow_ups": []}\n```',
            {"answer": "ok", "highlights": ["a"], "follow_ups": []},
        ),
        # Nested objects inside a fence must not end the match early.
        (
            '```\n{"answer": "ok", "detail": {"nested": {"deep": 1}}}\n```',
            {"answer": "ok", "detail": {"nested": {"deep": 1}}},
        ),
        # Prose around an unfenced object is tolerated.
        ('Here is the result: {"answer": "ok"} hope that helps', {"answer": "ok"}),
        # Braces inside string values are content, not structure.
        ('{"answer": "use {braces} here"}', {"answer": "use {braces} here"}),
        ('{"answer": "café \\"quoted\\""}', {"answer": 'café "quoted"'}),
        # An object wrapped in a list still yields the object; the caller
        # separately requires a non-empty "answer" before using it.
        ('[{"answer": "ok"}]', {"answer": "ok"}),
        # Empty object is a successful parse, distinct from failure (None).
        ("{}", {}),
    ],
)
def test_extract_json_parses_object_replies(raw: str, expected: dict) -> None:
    assert _extract_json(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   \n\t ",
        None,
        "no structured reply at all",
        "{'answer': 'single quotes'}",
        '{"answer": }',
        '```json\n{"answer": "ok",}\n```',  # trailing comma
        '{"answer": "ok"} {"answer": "second"}',  # ambiguous: two objects
        '{"answer": "ok"} trailing }',  # stray closing brace
        "[1, 2, 3]",  # valid JSON, but not an object
        "42",
    ],
)
def test_extract_json_fails_closed(raw) -> None:
    assert _extract_json(raw) is None  # type: ignore[arg-type]


# ── _copilot_fallback (deterministic answer when the narrator is offline) ───


def test_fallback_empty_snapshot_has_no_highlights_and_default_follow_ups() -> None:
    result = _copilot_fallback("How are we doing?", {})
    assert "offline" in result["answer"]
    assert result["highlights"] == []
    assert result["follow_ups"] == [
        "Show cost optimization",
        "Show benchmarking",
        "Show health monitor",
    ]


def test_fallback_none_sections_behave_like_missing_sections() -> None:
    snap = {"overview": None, "cost": None}
    assert _copilot_fallback("q", snap)["highlights"] == []
    nested = {
        "overview": {"customers": None, "revenue": None},
        "cost": {"totals": None, "recommendations": None},
    }
    assert _copilot_fallback("q", nested)["highlights"] == []


def test_fallback_zero_metrics_are_reported_not_dropped() -> None:
    snap = {
        "overview": {"customers": {"total": 0}, "revenue": {"mrr": 0}},
        "cost": {"totals": {"total_cost": 0, "gross_margin": 0}},
    }
    highlights = _copilot_fallback("q", snap)["highlights"]
    assert highlights[0] == "0 total customers on the platform."
    assert highlights[1] == "MRR is $0."
    assert highlights[2].endswith("cost is $0.00.")
    assert highlights[3] == "Gross margin is 0%."


def test_fallback_formats_money_and_keeps_highlight_order() -> None:
    snap = {
        "overview": {
            "customers": {"total": 42},
            "revenue": {"mrr": 1234567.89},
        },
        "cost": {"totals": {"total_cost": 1234.567, "gross_margin": -12.34}},
    }
    highlights = _copilot_fallback("q", snap)["highlights"]
    assert highlights[0] == "42 total customers on the platform."
    assert highlights[1] == "MRR is $1,234,568."
    assert highlights[2].endswith("cost is $1,234.57.")
    assert highlights[3] == "Gross margin is -12.34%."


def test_fallback_partial_snapshot_only_reports_present_metrics() -> None:
    snap = {"overview": {"revenue": {"mrr": 250.4}}}
    assert _copilot_fallback("q", snap)["highlights"] == ["MRR is $250."]


def test_fallback_follow_ups_use_recommendation_titles_capped_at_three() -> None:
    snap = {
        "cost": {
            "recommendations": [
                {"title": ""},
                {"detail": "no title key"},
                {"title": None},
                {"title": "First"},
                {"title": "Second"},
                {"title": "Third"},
                {"title": "Fourth"},
            ]
        }
    }
    assert _copilot_fallback("q", snap)["follow_ups"] == [
        "First",
        "Second",
        "Third",
    ]


def test_fallback_blank_recommendations_fall_back_to_defaults() -> None:
    snap = {"cost": {"recommendations": [{"title": ""}, {"title": None}, {}]}}
    assert _copilot_fallback("q", snap)["follow_ups"][0] == "Show cost optimization"


# ── _report_csv ─────────────────────────────────────────────────────────────


def test_report_csv_empty_sections_is_header_only() -> None:
    assert _report_csv([]) == "section,metric,value"
    assert _report_csv([{"title": "Growth", "metrics": []}]) == ("section,metric,value")


def test_report_csv_rows_follow_section_and_metric_order() -> None:
    sections = [
        {
            "title": "Growth",
            "metrics": [
                {"label": "Total customers", "value": 42},
                {"label": "Active customers", "value": 7},
            ],
        },
        {"title": "Revenue", "metrics": [{"label": "MRR", "value": 1200.5}]},
    ]
    assert _report_csv(sections) == (
        "section,metric,value\n"
        "Growth,Total customers,42\n"
        "Growth,Active customers,7\n"
        "Revenue,MRR,1200.5"
    )


def test_report_csv_commas_in_cells_cannot_add_columns() -> None:
    sections = [
        {
            "title": "Growth, Q1",
            "metrics": [{"label": "MRR, USD", "value": "1,200"}],
        }
    ]
    row = _report_csv(sections).splitlines()[1]
    assert row == "Growth  Q1,MRR  USD,1 200"
    assert len(row.split(",")) == 3


def test_report_csv_missing_values_are_empty_not_none_literal() -> None:
    # generate_report passes None for metrics the snapshot did not provide;
    # the export must show an empty cell, not the text "None". Zero is a
    # real value and must survive.
    sections = [
        {
            "title": "Revenue",
            "metrics": [
                {"label": "MRR", "value": None},
                {"label": "ARR", "value": 0},
                {"label": "Margin", "value": 0.0},
            ],
        }
    ]
    assert _report_csv(sections).splitlines()[1:] == [
        "Revenue,MRR,",
        "Revenue,ARR,0",
        "Revenue,Margin,0.0",
    ]


def test_report_csv_newlines_in_cells_cannot_add_rows() -> None:
    sections = [
        {
            "title": "Notes\nsection",
            "metrics": [{"label": "Status", "value": "line one\r\nline two"}],
        }
    ]
    lines = _report_csv(sections).splitlines()
    assert lines == ["section,metric,value", "Notes section,Status,line one line two"]


def test_report_csv_missing_keys_default_to_empty_cells() -> None:
    sections = [{"metrics": [{"value": 5}, {"label": "Only label"}, {}]}]
    assert _report_csv(sections).splitlines()[1:] == [",,5", ",Only label,", ",,"]


# ── Module constants the routes rely on ─────────────────────────────────────


def test_report_periods_cover_supported_windows() -> None:
    assert REPORT_PERIODS == {
        "daily": ("Daily", 1),
        "weekly": ("Weekly", 7),
        "monthly": ("Monthly", 30),
        "quarterly": ("Quarterly", 90),
    }


def test_search_types_are_unique_and_include_conversations() -> None:
    assert len(SEARCH_TYPES) == len(set(SEARCH_TYPES))
    # Conversation lookup is id-only and gated on _maybe_uuid; it must stay
    # in the default type set for that path to be reachable.
    assert "conversations" in SEARCH_TYPES
