"""Leads CSV export — the owner's copy of their leads.

Unit tests cover formula-injection safety and row shape. Route tests call
the handler with a stub session and check organization + project scoping,
the row cap, download headers and route ordering. The permission and
project dependencies themselves are covered by the tenant-isolation suite.
"""

from __future__ import annotations

import asyncio
import csv
import io
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

import pytest
from fastapi import HTTPException

from app.database.models.lead import LeadStatus, LeadTemperature
from app.middleware.project_context import ProjectContext
from app.services import lead_export_service as svc

NOW = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)


@dataclass
class FakeLead:
    name: Optional[str] = "Asha Rao"
    email: Optional[str] = "asha@example.com"
    phone: Optional[str] = "+919876543210"
    company: Optional[str] = None
    intent: Optional[str] = "Price enquiry"
    message: Optional[str] = "Please share the price."
    source: str = "website_chat"
    status: LeadStatus = LeadStatus.new
    temperature: LeadTemperature = LeadTemperature.warm
    score: int = 55
    extra: dict[str, Any] = field(default_factory=dict)
    created_at: Optional[datetime] = NOW
    updated_at: Optional[datetime] = NOW


def _parse(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


async def _collect(leads: list[FakeLead]) -> str:
    return "".join([line async for line in svc.stream_csv_export(leads)])  # type: ignore[arg-type]


# ── formula injection ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "value",
    [
        "=2+5",
        "+2+5",
        "-2+5",
        "@SUM(A1:A9)",
        "\t=2+5",
        "\r=2+5",
        '  =HYPERLINK("https://example.invalid")',
        "+919876543210",  # country-code phone: shown as text, never a formula
    ],
)
def test_formula_cells_are_neutralised(value: str) -> None:
    assert svc.csv_safe(value) == "'" + value


@pytest.mark.parametrize("value", ["Asha Rao", "asha@example.com", "98765 43210", ""])
def test_plain_cells_are_unchanged(value: str) -> None:
    assert svc.csv_safe(value) == value


def test_none_and_numbers() -> None:
    assert svc.csv_safe(None) == ""
    assert svc.csv_safe(55) == "55"


# ── document shape ───────────────────────────────────────────────────


def test_export_document_header_rows_and_quoting() -> None:
    lead = FakeLead(
        name="=cmd",
        message='Line one, with comma\nLine "two"',
        extra={
            "tags": ["repeat", "price-sensitive"],
            "notes": "Called once",
            "consent": "yes",
            "consent_source": "website_chat",
        },
    )
    text = asyncio.run(_collect([lead]))
    assert text.startswith("\ufeff")  # Excel reads Indian-language names
    rows = _parse(text)
    assert rows[0] == svc.CSV_COLUMNS
    row = dict(zip(rows[0], rows[1], strict=True))
    assert row["name"] == "'=cmd"
    assert row["phone"] == "'+919876543210"
    assert row["message"] == 'Line one, with comma\nLine "two"'
    assert row["status"] == "new"
    assert row["temperature"] == "warm"
    assert row["score"] == "55"
    assert row["tags"] == "repeat; price-sensitive"
    assert row["notes"] == "Called once"
    assert row["consent"] == "yes"
    assert row["created_at"] == NOW.isoformat()


def test_export_with_no_leads_is_header_only() -> None:
    rows = _parse(asyncio.run(_collect([])))
    assert rows == [svc.CSV_COLUMNS]


def test_junk_extra_values_do_not_break_export() -> None:
    lead = FakeLead(extra={"tags": "not-a-list", "notes": None})
    row = svc.lead_row(lead)  # type: ignore[arg-type]
    assert row["tags"] == ""
    assert row["notes"] is None


# ── route ────────────────────────────────────────────────────────────


class _StubScalars:
    def __init__(self, rows: list[FakeLead]) -> None:
        self._rows = rows

    def all(self) -> list[FakeLead]:
        return self._rows


class _StubSession:
    """Records the statement so scoping can be checked without a database."""

    def __init__(self, rows: list[FakeLead]) -> None:
        self._rows = rows
        self.statement: Any = None

    async def scalars(self, statement: Any) -> _StubScalars:
        self.statement = statement
        return _StubScalars(self._rows)


def _pctx() -> ProjectContext:
    return ProjectContext(
        user_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        membership_role="owner",
        project_id=uuid.uuid4(),
        project_slug="main",
        is_default_project=True,
    )


def _export(session: _StubSession, pctx: ProjectContext, **kwargs: Any) -> Any:
    from app.api.leads.routes import export_leads_csv

    return asyncio.run(
        export_leads_csv(
            q=kwargs.get("q"),
            status_=kwargs.get("status_"),
            temperature=kwargs.get("temperature"),
            _=None,  # permission dependency is exercised by the isolation suite
            pctx=pctx,
            session=session,  # type: ignore[arg-type]
        )
    )


async def _body(response: Any) -> str:
    return "".join([chunk async for chunk in response.body_iterator])


def test_export_route_scopes_to_organization_and_project() -> None:
    pctx = _pctx()
    session = _StubSession([FakeLead()])
    response = _export(session, pctx, status_="new")

    compiled = str(session.statement.compile(compile_kwargs={"literal_binds": False}))
    assert "leads.organization_id" in compiled
    assert "leads.project_id" in compiled
    assert "leads.deleted_at IS NULL" in compiled
    assert "leads.status" in compiled
    params = session.statement.compile().params
    assert pctx.organization_id in params.values()
    assert pctx.project_id in params.values()

    assert response.media_type == "text/csv; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-truncated"] == "false"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="oraone-leads-')
    assert disposition.endswith('.csv"')
    rows = _parse(asyncio.run(_body(response)))
    assert rows[0] == svc.CSV_COLUMNS
    assert len(rows) == 2


def test_export_route_reports_truncation_at_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(svc, "EXPORT_ROW_CAP", 2)
    session = _StubSession([FakeLead(), FakeLead(), FakeLead()])
    response = _export(session, _pctx())
    assert response.headers["x-row-cap"] == "2"
    assert response.headers["x-truncated"] == "true"
    rows = _parse(asyncio.run(_body(response)))
    assert len(rows) == 3  # header + capped rows


def test_export_route_rejects_unknown_status() -> None:
    with pytest.raises(HTTPException) as exc:
        _export(_StubSession([]), _pctx(), status_="bogus")
    assert exc.value.status_code == 422


def test_export_route_is_not_captured_by_lead_id() -> None:
    from app.api.leads.routes import router

    paths = [getattr(route, "path", "") for route in router.routes]
    assert paths.index("/api/leads/export.csv") < paths.index("/api/leads/{lead_id}")
