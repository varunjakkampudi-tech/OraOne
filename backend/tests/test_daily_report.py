"""Daily results report: window math, counts, change, no personal data."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.services.analytics_service.daily_report import (
    _resolve_timezone,
    _summary_line,
    daily_report,
    day_window,
)

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")


class FakeSession:
    """Returns queued scalar counts in call order."""

    def __init__(self, values: list[int]) -> None:
        self._values = list(values)
        self.calls = 0

    async def scalar(self, stmt) -> int:
        self.calls += 1
        return self._values.pop(0)


def test_day_window_ist_is_utc_offset() -> None:
    start, end = day_window(date(2026, 12, 22), ZoneInfo("Asia/Kolkata"))
    assert start == datetime(2026, 12, 21, 18, 30, tzinfo=timezone.utc)
    assert end == datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc)


def test_unknown_timezone_rejected() -> None:
    with pytest.raises(ValueError):
        _resolve_timezone("Not/AZone")


def test_summary_line_empty_day_is_honest() -> None:
    counts = {
        "conversations": 0,
        "messages": 0,
        "answers_sent": 0,
        "qualified_conversations": 0,
        "leads_captured": 0,
        "needs_person": 0,
    }
    assert "No customer conversations" in _summary_line(date(2026, 12, 22), counts)


@pytest.mark.asyncio
async def test_daily_report_counts_change_and_no_personal_data() -> None:
    # today: conv, qualified, leads, needs_person, messages, answers
    # previous day: same order; then open needs-person total.
    session = FakeSession([10, 4, 3, 1, 40, 18, 6, 2, 1, 0, 20, 9, 2])
    report = await daily_report(session, ORG_ID, day=date(2026, 12, 22))

    assert report["date"] == "2026-12-22"
    assert report["timezone"] == "Asia/Kolkata"
    assert report["counts"] == {
        "conversations": 10,
        "messages": 40,
        "answers_sent": 18,
        "qualified_conversations": 4,
        "leads_captured": 3,
        "needs_person": 1,
    }
    assert report["change_vs_previous_day"]["conversations"] == 4
    assert report["change_vs_previous_day"]["leads_captured"] == 2
    assert report["open_needs_person"] == 2
    assert "10 conversation(s)" in report["summary"]
    assert "need a person" in report["summary"]
    # Counts only: no personal-data keys anywhere in the payload.
    assert "@" not in str(report)
    for forbidden in ("email", "phone", "name", "question", "content"):
        assert forbidden not in report["counts"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_day",
    [date(9999, 12, 31), date(1, 1, 1), date(1999, 12, 31)],
)
async def test_implausible_report_dates_rejected_not_500(bad_day) -> None:
    with pytest.raises(ValueError):
        await daily_report(FakeSession([]), ORG_ID, day=bad_day)


@pytest.mark.asyncio
async def test_future_report_date_rejected() -> None:
    tomorrow = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
    with pytest.raises(ValueError):
        await daily_report(FakeSession([]), ORG_ID, day=tomorrow)
