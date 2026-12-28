"""Leads CSV export — one row per lead, safe to open in a spreadsheet.

The export is the owner's copy of their leads (Excel, Google Sheets, or
another CRM). Values are written exactly as stored, with one exception:
cells a spreadsheet would run as a formula are neutralised, because lead
fields come from website visitors and must never execute on the owner's
machine.
"""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Iterable
from typing import Any

from app.database.models.lead import Lead

# One export is capped so a single request stays bounded; the route reports
# truncation in a response header instead of silently dropping rows.
EXPORT_ROW_CAP = 10_000

CSV_COLUMNS = [
    "name",
    "email",
    "phone",
    "company",
    "intent",
    "message",
    "source",
    "status",
    "temperature",
    "score",
    "tags",
    "notes",
    "consent",
    "consent_source",
    "created_at",
    "updated_at",
]

# First characters a spreadsheet treats as the start of a formula. Tab and
# carriage return are included because some parsers strip them before
# checking, which would expose a formula behind them.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: Any) -> str:
    """Neutralise spreadsheet formula injection in one cell.

    A leading apostrophe makes the spreadsheet show the value as text. It
    also applies to phone numbers stored with a country code (``+91…``),
    which is the standard safe behaviour. Leading spaces are checked too,
    because spreadsheets trim them before deciding a cell is a formula.
    """
    if value is None:
        return ""
    text = str(value)
    if text.lstrip(" ")[:1] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def _iso(value: Any) -> str:
    return value.isoformat() if value is not None else ""


def lead_row(lead: Lead) -> dict[str, Any]:
    """Flatten one lead to the export columns (raw values, not display labels)."""
    extra = lead.extra or {}
    raw_tags = extra.get("tags")
    tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else []
    return {
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "intent": lead.intent,
        "message": lead.message,
        "source": lead.source,
        "status": lead.status.value,
        "temperature": lead.temperature.value,
        "score": lead.score,
        "tags": "; ".join(tags),
        "notes": extra.get("notes") or None,
        "consent": extra.get("consent") or None,
        "consent_source": extra.get("consent_source") or None,
        "created_at": _iso(lead.created_at),
        "updated_at": _iso(lead.updated_at),
    }


def _line(values: Iterable[Any]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer).writerow([csv_safe(v) for v in values])
    return buffer.getvalue()


async def stream_csv_export(leads: Iterable[Lead]) -> AsyncIterator[str]:
    """Yield the CSV document line by line, header first.

    Starts with a UTF-8 byte-order mark so Excel reads names in Indian
    languages correctly instead of showing broken characters.
    """
    yield "\ufeff" + _line(CSV_COLUMNS)
    for lead in leads:
        row = lead_row(lead)
        yield _line(row[column] for column in CSV_COLUMNS)
