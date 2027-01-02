"""Platform billing summary, invoice records and cross-tenant usage totals.

Invoice records are read-only views of rows that already exist. Free
beta collects no payment and issues no invoice, so an empty list is
the expected state today; nothing here creates, charges, voids or
sends an invoice, and no payment provider is called. The provider
invoice identifier and any hosted invoice URL are deliberately not
exposed: a hosted URL can act as a capability link, and neither is
needed to reconcile the records held here.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.billing import Invoice, Plan, Subscription
from app.database.models.organization import Organization
from app.database.models.usage import UsageCounter
from app.services.platform_admin.common import _count, _mrr_cents


# --------------------------------------------------------------------------- #
# Billing                                                                      #
# --------------------------------------------------------------------------- #
async def billing(session: AsyncSession) -> dict[str, Any]:
    mrr = round(await _mrr_cents(session) / 100, 2)
    statuses = (
        await session.execute(
            select(
                cast(Subscription.status, String), func.count(Subscription.id)
            ).group_by(cast(Subscription.status, String))
        )
    ).all()
    plan_dist = (
        await session.execute(
            select(Plan.name, func.count(Subscription.id))
            .join(Subscription, Subscription.plan_id == Plan.id)
            .group_by(Plan.name)
        )
    ).all()
    active = await _count(
        session,
        select(func.count(Subscription.id)).where(
            cast(Subscription.status, String) == "active"
        ),
    )
    canceled = await _count(
        session,
        select(func.count(Subscription.id)).where(
            cast(Subscription.status, String) == "canceled"
        ),
    )
    total_subs = await _count(session, select(func.count(Subscription.id)))
    churn = round((canceled / total_subs) * 100, 2) if total_subs else 0.0
    return {
        "mrr": mrr,
        "arr": round(mrr * 12, 2),
        "active_subscriptions": active,
        "total_subscriptions": total_subs,
        "churn_rate": churn,
        "by_status": [{"status": s[0], "count": int(s[1])} for s in statuses],
        "by_plan": [{"plan": p[0], "count": int(p[1])} for p in plan_dist],
        # Real invoice rows only. Free beta collects no payment, so an
        # empty list is the expected, honest state.
        "invoices_by_status": [
            {"status": s[0], "count": int(s[1])}
            for s in (
                await session.execute(
                    select(
                        cast(Invoice.status, String), func.count(Invoice.id)
                    ).group_by(cast(Invoice.status, String))
                )
            ).all()
        ],
        "billing_note": "Free beta: billing is off, no payment is "
        "collected and no invoice is issued to customers today.",
    }


# --------------------------------------------------------------------------- #
# Usage                                                                        #
# --------------------------------------------------------------------------- #
async def usage(session: AsyncSession, limit: int = 50) -> dict[str, Any]:
    totals = (
        await session.execute(
            select(UsageCounter.metric, func.sum(UsageCounter.value))
            .group_by(UsageCounter.metric)
            .order_by(func.sum(UsageCounter.value).desc())
        )
    ).all()
    top_orgs = (
        await session.execute(
            select(Organization.name, func.sum(UsageCounter.value))
            .join(Organization, Organization.id == UsageCounter.organization_id)
            .group_by(Organization.name)
            .order_by(func.sum(UsageCounter.value).desc())
            .limit(min(limit, 100))
        )
    ).all()
    return {
        "totals": [{"metric": t[0], "value": int(t[1] or 0)} for t in totals],
        "top_organizations": [
            {"name": o[0], "value": int(o[1] or 0)} for o in top_orgs
        ],
    }


# --------------------------------------------------------------------------- #
# Invoice records (read-only)                                                  #
# --------------------------------------------------------------------------- #
# One export never carries more than this many rows; the caller is told
# when the matching set was cut short so a partial file is never
# mistaken for the complete record set.
INVOICE_EXPORT_CAP = 1000

_INVOICE_NOTE = (
    "Free beta: billing is off and no invoice is issued to customers "
    "today, so no records is the expected state. This view only reads "
    "invoice rows that already exist; it creates, charges, voids and "
    "sends nothing."
)


def _invoice_conditions(q: Optional[str], status_filter: Optional[str]) -> list[Any]:
    conditions: list[Any] = []
    if status_filter:
        conditions.append(cast(Invoice.status, String) == status_filter)
    term = (q or "").strip()
    if term:
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                Invoice.number.ilike(pattern, escape="\\"),
                Organization.name.ilike(pattern, escape="\\"),
                Invoice.description.ilike(pattern, escape="\\"),
            )
        )
    return conditions


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    aware = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return aware.isoformat()


def _invoice_dict(invoice: Invoice, organization_name: Optional[str]) -> dict[str, Any]:
    status = invoice.status
    return {
        "id": str(invoice.id),
        "number": invoice.number,
        "organization_id": str(invoice.organization_id),
        "organization_name": organization_name,
        # Exact stored minor units; never a rounded float.
        "amount_cents": int(invoice.amount_cents),
        "currency": invoice.currency,
        "status": status.value if hasattr(status, "value") else str(status),
        "description": invoice.description,
        "created_at": _iso(invoice.created_at),
        "updated_at": _iso(invoice.updated_at),
    }


async def _invoice_rows(
    session: AsyncSession,
    *,
    q: Optional[str],
    status_filter: Optional[str],
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    stmt = (
        select(Invoice, Organization.name)
        .join(Organization, Organization.id == Invoice.organization_id)
        .where(*_invoice_conditions(q, status_filter))
        .order_by(Invoice.created_at.desc(), Invoice.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()
    return [_invoice_dict(row[0], row[1]) for row in rows]


async def list_invoices(
    session: AsyncSession,
    *,
    q: Optional[str] = None,
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """One page of invoice records, newest first, with filtered totals.

    ``totals`` sums the whole filtered set (not just the page) in
    exact minor units per currency and status, so amounts in
    different currencies are never added together.
    """
    conditions = _invoice_conditions(q, status_filter)
    total = await _count(
        session,
        select(func.count(Invoice.id))
        .join(Organization, Organization.id == Invoice.organization_id)
        .where(*conditions),
    )
    totals = (
        await session.execute(
            select(
                Invoice.currency,
                cast(Invoice.status, String),
                func.count(Invoice.id),
                func.sum(Invoice.amount_cents),
            )
            .join(Organization, Organization.id == Invoice.organization_id)
            .where(*conditions)
            .group_by(Invoice.currency, cast(Invoice.status, String))
            .order_by(Invoice.currency, cast(Invoice.status, String))
        )
    ).all()
    return {
        "items": await _invoice_rows(
            session,
            q=q,
            status_filter=status_filter,
            limit=limit,
            offset=offset,
        ),
        "total": total,
        "limit": limit,
        "offset": offset,
        "totals": [
            {
                "currency": t[0],
                "status": t[1],
                "count": int(t[2]),
                "amount_cents": int(t[3] or 0),
            }
            for t in totals
        ],
        "export_cap": INVOICE_EXPORT_CAP,
        "note": _INVOICE_NOTE,
    }


def _csv_safe(value: Optional[str]) -> str:
    """Neutralise spreadsheet formula injection in text cells."""
    text = value or ""
    # Spreadsheets may trim leading blanks before evaluating a cell, so
    # check the first non-blank character, not just the first character.
    if text.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@", "|", "%"):
        return "'" + text
    return text


async def export_invoices_csv(
    session: AsyncSession,
    *,
    q: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> tuple[str, int, bool]:
    """CSV of matching invoice records, capped, newest first.

    Returns ``(csv_text, row_count, truncated)``. One extra row past
    the cap is read so truncation is reported from evidence, not
    guessed from the row count alone.
    """
    rows = await _invoice_rows(
        session,
        q=q,
        status_filter=status_filter,
        limit=INVOICE_EXPORT_CAP + 1,
        offset=0,
    )
    truncated = len(rows) > INVOICE_EXPORT_CAP
    rows = rows[:INVOICE_EXPORT_CAP]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "number",
            "organization",
            "organization_id",
            "status",
            "amount_cents",
            "currency",
            "description",
            "created_at",
            "updated_at",
            "invoice_id",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                _csv_safe(row["number"]),
                _csv_safe(row["organization_name"]),
                row["organization_id"],
                row["status"],
                row["amount_cents"],
                _csv_safe(row["currency"]),
                _csv_safe(row["description"]),
                row["created_at"] or "",
                row["updated_at"] or "",
                row["id"],
            ]
        )
    return buffer.getvalue(), len(rows), truncated


class InvoiceUnavailable(RuntimeError):
    """The invoice store could not be read.

    Raised instead of answering "not found" or an empty record when
    the read itself failed, so an unreadable store is never mistaken
    for a missing invoice.
    """


def _enum_text(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


async def get_invoice_detail(
    session: AsyncSession, invoice_id: uuid.UUID
) -> Optional[dict[str, Any]]:
    """One invoice record with its organization and subscription link.

    Read-only reconciliation view of a row that already exists. The
    linked subscription is reported as it stands now, not as it stood
    when the invoice was recorded — only its current state is stored.
    Provider identifiers (invoice, customer, subscription) and the
    hosted invoice URL are never returned. Returns ``None`` when no
    such invoice exists; raises :class:`InvoiceUnavailable` when the
    store cannot be read.
    """
    try:
        row = (
            await session.execute(
                select(
                    Invoice,
                    Organization.name,
                    Organization.slug,
                    Organization.plan,
                    Organization.deleted_at,
                )
                .join(Organization, Organization.id == Invoice.organization_id)
                .where(Invoice.id == invoice_id)
            )
        ).first()
        if row is None:
            return None
        invoice, org_name, org_slug, org_plan, org_deleted_at = row

        subscription: Optional[dict[str, Any]] = None
        if invoice.subscription_id is not None:
            sub_row = (
                await session.execute(
                    select(Subscription, Plan.name, Plan.code)
                    .join(Plan, Plan.id == Subscription.plan_id)
                    .where(Subscription.id == invoice.subscription_id)
                )
            ).first()
            if sub_row is not None:
                sub, plan_name, plan_code = sub_row
                subscription = {
                    "id": str(sub.id),
                    "plan_name": plan_name,
                    "plan_code": _enum_text(plan_code),
                    "status": _enum_text(sub.status),
                    "billing_cycle": _enum_text(sub.billing_cycle),
                    "current_period_start": _iso(sub.current_period_start),
                    "current_period_end": _iso(sub.current_period_end),
                    "cancel_at_period_end": bool(sub.cancel_at_period_end),
                }

        org_totals = (
            await session.execute(
                select(
                    Invoice.currency,
                    cast(Invoice.status, String),
                    func.count(Invoice.id),
                    func.sum(Invoice.amount_cents),
                )
                .where(Invoice.organization_id == invoice.organization_id)
                .group_by(Invoice.currency, cast(Invoice.status, String))
                .order_by(Invoice.currency, cast(Invoice.status, String))
            )
        ).all()
    except SQLAlchemyError as exc:
        raise InvoiceUnavailable(str(exc)) from exc

    detail = _invoice_dict(invoice, org_name)
    detail.update(
        {
            "organization_slug": org_slug,
            "organization_plan": _enum_text(org_plan),
            "organization_deleted": org_deleted_at is not None,
            # Whether the record names a subscription at all, kept
            # separate from the subscription block so a link whose
            # row no longer exists is stated, not silently dropped.
            "subscription_linked": invoice.subscription_id is not None,
            "subscription": subscription,
            "organization_invoice_totals": [
                {
                    "currency": t[0],
                    "status": t[1],
                    "count": int(t[2]),
                    "amount_cents": int(t[3] or 0),
                }
                for t in org_totals
            ],
            "note": _INVOICE_NOTE,
        }
    )
    return detail
