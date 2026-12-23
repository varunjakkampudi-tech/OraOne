"""Daily report email: opt-in only, due time, dedupe, honest counts."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app.services.analytics_service import daily_report_email as dre

ORG_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
IST = ZoneInfo("Asia/Kolkata")
# 2026-12-23 09:00 IST == 03:30 UTC; report for 2026-12-22 is due.
DUE_NOW = datetime(2026, 12, 23, 3, 30, tzinfo=timezone.utc)


class FakeOrg:
    def __init__(self, settings: dict | None = None) -> None:
        self.id = ORG_ID
        self.name = "Test Store"
        self.settings = settings or {}
        self.deleted_at = None


class FakeResult:
    def __init__(self, orgs: list[FakeOrg]) -> None:
        self._orgs = orgs

    def scalars(self):
        return self

    def all(self):
        return self._orgs


class FakeSession:
    def __init__(self, orgs: list[FakeOrg]) -> None:
        self._orgs = orgs
        self.committed = False

    async def execute(self, stmt):
        return FakeResult(self._orgs)

    async def scalar(self, stmt):
        return self._orgs[0] if self._orgs else None

    async def commit(self) -> None:
        self.committed = True

    def begin_nested(self):
        session = self

        class _Savepoint:
            async def __aenter__(self):
                return session

            async def __aexit__(self, *exc):
                return False

        return _Savepoint()


def _report_stub(*args, **kwargs):
    return {
        "date": "2026-12-22",
        "summary": "On 2026-12-22: 3 conversation(s).",
        "counts": {
            "conversations": 3,
            "messages": 9,
            "answers_sent": 4,
            "qualified_conversations": 1,
            "leads_captured": 2,
            "needs_person": 1,
        },
        "open_needs_person": 1,
    }


async def _async_report(*args, **kwargs):
    return _report_stub()


@pytest.fixture(autouse=True)
def _mail_ready(monkeypatch):
    monkeypatch.setattr(dre.email_service, "delivery_configured", lambda: True)
    monkeypatch.setattr(dre, "daily_report", _async_report)


def test_due_only_from_8am_local() -> None:
    before = datetime(2026, 12, 23, 1, 30, tzinfo=timezone.utc)  # 07:00 IST
    assert dre.due_report_date(before, IST) is None
    assert dre.due_report_date(DUE_NOW, IST) == date(2026, 12, 22)


@pytest.mark.asyncio
async def test_opted_out_org_gets_nothing(monkeypatch) -> None:
    sent = []
    monkeypatch.setattr(
        dre.email_service, "send_email", lambda **kw: sent.append(kw) or True
    )
    counts = await dre.deliver_due_daily_reports(FakeSession([FakeOrg()]), now=DUE_NOW)
    assert counts["sent"] == 0
    assert sent == []


@pytest.mark.asyncio
async def test_opted_in_org_emailed_once_and_deduped(monkeypatch) -> None:
    sent = []
    monkeypatch.setattr(
        dre.email_service, "send_email", lambda **kw: sent.append(kw) or True
    )

    async def recipients(session, org_id):
        return ["owner@example.com"]

    monkeypatch.setattr(dre, "org_admin_recipients", recipients)
    org = FakeOrg({"daily_report_email": {"enabled": True, "timezone": "Asia/Kolkata"}})
    session = FakeSession([org])

    first = await dre.deliver_due_daily_reports(session, now=DUE_NOW)
    second = await dre.deliver_due_daily_reports(session, now=DUE_NOW)

    assert first["sent"] == 1
    assert second["sent"] == 0
    assert len(sent) == 1
    assert sent[0]["template"] == "daily_report.html"
    assert sent[0]["idempotency_key"].startswith("daily-report:")
    assert "2026-12-22" in sent[0]["idempotency_key"]
    # Counts only: no visitor contact fields in the email context.
    assert set(sent[0]["context"]) == {
        "business_name",
        "date",
        "summary",
        "conversations",
        "answers_sent",
        "qualified_conversations",
        "leads_captured",
        "needs_person",
        "open_needs_person",
    }


@pytest.mark.asyncio
async def test_failed_send_stays_pending_for_retry(monkeypatch) -> None:
    monkeypatch.setattr(dre.email_service, "send_email", lambda **kw: False)

    async def recipients(session, org_id):
        return ["owner@example.com"]

    monkeypatch.setattr(dre, "org_admin_recipients", recipients)
    org = FakeOrg({"daily_report_email": {"enabled": True, "timezone": "Asia/Kolkata"}})
    counts = await dre.deliver_due_daily_reports(FakeSession([org]), now=DUE_NOW)
    assert counts == {"sent": 0, "failed": 1, "skipped": 0, "no_recipients": 0}
    assert "sent" not in org.settings["daily_report_email"]


@pytest.mark.asyncio
async def test_update_settings_validates_timezone() -> None:
    org = FakeOrg()
    session = FakeSession([org])
    with pytest.raises(ValueError):
        await dre.update_daily_report_settings(
            session, ORG_ID, enabled=True, timezone_name="Not/AZone"
        )
    result = await dre.update_daily_report_settings(
        session, ORG_ID, enabled=True, timezone_name="Asia/Kolkata"
    )
    assert result == {
        "enabled": True,
        "timezone": "Asia/Kolkata",
        "send_hour_local": 8,
        "delivery_configured": True,
    }
    assert session.committed


@pytest.mark.asyncio
async def test_one_org_failure_does_not_block_other_orgs(monkeypatch) -> None:
    sent = []
    monkeypatch.setattr(
        dre.email_service, "send_email", lambda **kw: sent.append(kw) or True
    )
    bad_id = uuid.UUID("33333333-3333-4333-8333-333333333333")

    async def recipients(session, org_id):
        if org_id == bad_id:
            raise RuntimeError("boom")
        return ["owner@example.com"]

    monkeypatch.setattr(dre, "org_admin_recipients", recipients)
    settings = {"daily_report_email": {"enabled": True, "timezone": "Asia/Kolkata"}}
    bad = FakeOrg(dict(settings))
    bad.id = bad_id
    good = FakeOrg({"daily_report_email": dict(settings["daily_report_email"])})
    counts = await dre.deliver_due_daily_reports(FakeSession([bad, good]), now=DUE_NOW)
    assert counts["sent"] == 1
    assert counts["failed"] == 1
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_already_sent_match_is_case_insensitive(monkeypatch) -> None:
    sent = []
    monkeypatch.setattr(
        dre.email_service, "send_email", lambda **kw: sent.append(kw) or True
    )

    async def recipients(session, org_id):
        return ["owner@example.com"]

    monkeypatch.setattr(dre, "org_admin_recipients", recipients)
    org = FakeOrg(
        {
            "daily_report_email": {
                "enabled": True,
                "timezone": "Asia/Kolkata",
                "sent": {"2026-12-22": ["Owner@Example.com"]},
            }
        }
    )
    counts = await dre.deliver_due_daily_reports(FakeSession([org]), now=DUE_NOW)
    assert counts["sent"] == 0
    assert sent == []
