"""Auxiliary AI cost recording (Super Admin section 12).

Hourly error buckets (migration 0091), backup-status records (0090)
and per-reply AI cost already existed; the genuinely missing piece
was the spend that produces no reply row. Settling a reservation
that carries a purpose now records one ``ai_auxiliary_calls`` row at
the same settled micro-USD the usage counters keep, and the console
reports it beside reply cost by purpose. Refunds and reply paths
record nothing here.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.database.models.ai_auxiliary_call import AiAuxiliaryCall
from app.services.platform_admin import console as console_mod
from app.services.usage_service import ai_reservations

BACKEND = Path(__file__).resolve().parents[1]
ORG = uuid.uuid4()


class _Session:
    def __init__(self, fail_flush=False):
        self.added: list = []
        self.fail_flush = fail_flush

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        if self.fail_flush:
            raise RuntimeError("table missing")

    def begin_nested(self):
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def _nested():
            yield

        return _nested()


@pytest.fixture(autouse=True)
def _stub_meters(monkeypatch):
    async def reserve_metered(*_args, **_kwargs):
        return True

    async def settle_metered(*_args, **_kwargs):
        return None

    async def reserve_tokens(*_args, **_kwargs):
        return True

    async def settle_tokens(*_args, **_kwargs):
        return None

    monkeypatch.setattr(ai_reservations, "reserve_metered", reserve_metered)
    monkeypatch.setattr(ai_reservations, "settle_metered", settle_metered)
    monkeypatch.setattr(ai_reservations, "reserve_ai_tokens", reserve_tokens)
    monkeypatch.setattr(ai_reservations, "settle_ai_tokens", settle_tokens)


async def _reserve(purpose=None, count_message=False):
    return await ai_reservations.reserve_ai_call(
        _Session(),
        ORG,
        model="google/gemini-2.5-flash",
        prompt_tokens=100,
        max_output_tokens=20,
        count_message=count_message,
        purpose=purpose,
    )


@pytest.mark.asyncio
async def test_settle_with_token_split_records_recorded_cost():
    reservation = await _reserve(purpose="title")
    assert reservation is not None
    session = _Session()
    await ai_reservations.settle_ai_call(
        session,
        reservation,
        actual_tokens=130,
        actual_prompt_tokens=100,
        actual_completion_tokens=30,
    )
    assert len(session.added) == 1
    row = session.added[0]
    assert isinstance(row, AiAuxiliaryCall)
    assert row.organization_id == ORG
    assert row.purpose == "title"
    assert row.prompt_tokens == 100
    assert row.completion_tokens == 30
    assert row.total_tokens == 130
    assert row.cost_status == "recorded"
    assert row.cost_micro_usd > 0


@pytest.mark.asyncio
async def test_settle_without_split_records_reserved_estimate():
    reservation = await _reserve(purpose="document_embedding")
    assert reservation is not None
    session = _Session()
    await ai_reservations.settle_ai_call(
        session, reservation, actual_tokens=reservation.token_estimate
    )
    assert len(session.added) == 1
    row = session.added[0]
    assert row.cost_status == "estimated"
    assert row.cost_micro_usd == reservation.cost_micro_reserved
    assert row.prompt_tokens is None
    assert row.completion_tokens is None


@pytest.mark.asyncio
async def test_reply_path_and_refund_record_nothing():
    reply = await _reserve(purpose=None, count_message=True)
    assert reply is not None
    session = _Session()
    await ai_reservations.settle_ai_call(
        session,
        reply,
        actual_tokens=50,
        actual_prompt_tokens=40,
        actual_completion_tokens=10,
    )
    assert session.added == []

    aux = await _reserve(purpose="workflow", count_message=True)
    assert aux is not None
    await ai_reservations.refund_ai_call(session, aux)
    assert session.added == []


def test_purpose_labels_are_sanitised():
    assert ai_reservations._clean_purpose(None) is None
    assert ai_reservations._clean_purpose("Title") == "title"
    assert ai_reservations._clean_purpose("follow-up suggestions!") == (
        "follow_up_suggestions"
    )
    assert ai_reservations._clean_purpose("!!!") == "auxiliary"


class _ConsoleSession:
    """Scalar sequence for reply cost; execute rows for auxiliary cost."""

    def __init__(self, scalars, aux_rows):
        self._scalars = iter(scalars)
        self._aux_rows = aux_rows

    async def scalar(self, _stmt):
        return next(self._scalars)

    async def execute(self, _stmt):
        rows = self._aux_rows
        if isinstance(rows, Exception):
            raise rows

        class _Result:
            def all(self):
                return rows

        return _Result()


@pytest.mark.asyncio
async def test_console_reports_auxiliary_cost_by_purpose_and_total():
    # tokens, messages, ai_replies, cost_rows, status_rows, stored sum
    session = _ConsoleSession(
        [9000, 40, 20, 20, 20, 0.25],
        [("title", 12, 30_000), ("document_embedding", 3, 20_000)],
    )
    result = await console_mod._ai_usage(session, datetime.now(timezone.utc))
    assert result["auxiliary_calls"] == 15
    assert result["auxiliary_cost_usd"] == 0.05
    assert result["auxiliary_by_purpose"] == [
        {"purpose": "title", "calls": 12, "cost_usd": 0.03},
        {"purpose": "document_embedding", "calls": 3, "cost_usd": 0.02},
    ]
    assert result["total_recorded_cost_usd"] == 0.3
    assert "recorded separately by purpose" in result["cost_note"]


@pytest.mark.asyncio
async def test_console_auxiliary_unreadable_is_none_not_zero():
    session = _ConsoleSession(
        [9000, 40, 20, 20, 20, 0.25], RuntimeError("table missing")
    )
    result = await console_mod._ai_usage(session, datetime.now(timezone.utc))
    assert result["auxiliary_calls"] is None
    assert result["auxiliary_cost_usd"] is None
    assert result["auxiliary_by_purpose"] == []
    assert result["total_recorded_cost_usd"] is None
    assert result["stored_cost_usd"] == 0.25


def test_auxiliary_migration_shape():
    path = BACKEND / "alembic" / "versions" / "20270102_0102_ai_auxiliary_calls.py"
    spec = importlib.util.spec_from_file_location("migration_0102", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0102_ai_auxiliary_calls"
    assert module.down_revision == "0101_retention_prune_runs"
    assert module.TENANT_TABLES == ("ai_auxiliary_calls",)
    text = path.read_text()
    assert "ENABLE ROW LEVEL SECURITY" in text
    assert "FORCE ROW LEVEL SECURITY" in text
    assert "app_current_org_id()" in text
    assert "bypass_rls" in text


@pytest.mark.asyncio
async def test_record_failure_never_breaks_the_settled_call():
    # The provider call already happened and counters are settled; a
    # failed observability record is logged, not raised.
    reservation = await _reserve(purpose="scope_classification")
    assert reservation is not None
    session = _Session(fail_flush=True)
    await ai_reservations.settle_ai_call(session, reservation, actual_tokens=10)
