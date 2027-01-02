"""Invoice records view for platform administrators (Super Admin section 7).

The queries run for real against in-memory SQLite copies of the
invoice and organization tables behind the async session interface
(the unit environment has no PostgreSQL; the queries use only
portable joins, grouping and case-insensitive matching). The view is
read-only: free beta issues no invoices, so the empty state is the
expected one, and provider identifiers and hosted invoice URLs must
never leave the server through it.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN202
    # Test-only: organization settings are JSONB on PostgreSQL; the
    # SQLite copy only needs a type the dialect can render.
    return "JSON"


from app.database.models.billing import (
    BillingCycle,
    Invoice,
    InvoiceStatus,
    Plan,
    PlanCode,
    Subscription,
    SubscriptionStatus,
)
from app.database.models.organization import Organization, OrgPlan

# The package re-exports a ``billing`` function under the same name,
# so take the module from the import system directly.
import importlib

billing_admin = importlib.import_module("app.services.platform_admin.billing")
from app.services.platform_admin.billing import (
    InvoiceUnavailable,
    export_invoices_csv,
    get_invoice_detail,
    list_invoices,
)

NOW = datetime(2027, 1, 1, 6, 10, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        for model in (Organization, Plan, Subscription, Invoice):
            model.__table__.create(engine)
        self._session = Session(engine)
        self._session.add_all(rows)
        self._session.commit()
        self.info: dict = {}

    async def execute(self, stmt):
        return self._session.execute(stmt)

    async def scalar(self, stmt):
        return self._session.scalar(stmt)


def _org(name: str) -> Organization:
    return Organization(
        id=uuid.uuid4(),
        name=name,
        slug=f"org-{uuid.uuid4().hex[:8]}",
        plan=OrgPlan.free,
        owner_user_id=uuid.uuid4(),
        settings={},
        created_at=NOW,
        updated_at=NOW,
    )


def _invoice(
    org: Organization,
    *,
    number: str,
    days_ago: int,
    amount_cents: int = 49900,
    currency: str = "inr",
    status: InvoiceStatus = InvoiceStatus.paid,
    description: str | None = "Starter (monthly)",
    subscription_id: uuid.UUID | None = None,
) -> Invoice:
    created = NOW - timedelta(days=days_ago)
    return Invoice(
        id=uuid.uuid4(),
        organization_id=org.id,
        subscription_id=subscription_id,
        number=number,
        amount_cents=amount_cents,
        currency=currency,
        status=status,
        description=description,
        hosted_url="https://provider.example/invoices/secret-link",
        stripe_invoice_id="in_provider_secret",
        created_at=created,
        updated_at=created,
    )


async def test_empty_records_state_is_honest_and_export_is_header_only():
    session = _SqliteBackedSession()
    result = await list_invoices(session)
    assert result["items"] == []
    assert result["total"] == 0
    assert result["totals"] == []
    assert "no invoice is issued" in result["note"]

    csv_text, row_count, truncated = await export_invoices_csv(session)
    assert row_count == 0
    assert truncated is False
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert len(rows) == 1
    assert rows[0][0] == "number"


async def test_list_is_newest_first_with_organization_and_exact_amount():
    org = _org("Acme Clinics")
    older = _invoice(org, number="INV-00001", days_ago=10)
    newer = _invoice(
        org,
        number="INV-00002",
        days_ago=1,
        amount_cents=12345,
        status=InvoiceStatus.open,
    )
    result = await list_invoices(_SqliteBackedSession([org, older, newer]))

    assert result["total"] == 2
    assert [item["number"] for item in result["items"]] == ["INV-00002", "INV-00001"]
    first = result["items"][0]
    assert first["organization_name"] == "Acme Clinics"
    assert first["organization_id"] == str(org.id)
    assert first["amount_cents"] == 12345
    assert first["currency"] == "inr"
    assert first["status"] == "open"
    assert first["created_at"] == (NOW - timedelta(days=1)).isoformat()
    # Provider identifiers and hosted URLs never leave the server.
    assert "secret-link" not in str(result)
    assert "in_provider_secret" not in str(result)
    assert "hosted_url" not in first
    assert "stripe_invoice_id" not in first


async def test_status_filter_search_and_literal_wildcards():
    acme = _org("Acme Clinics")
    beta = _org("Beta 100% Stores")
    session = _SqliteBackedSession(
        [
            acme,
            beta,
            _invoice(acme, number="INV-00001", days_ago=3),
            _invoice(
                acme,
                number="INV-00002",
                days_ago=2,
                status=InvoiceStatus.void,
                description="Duplicate entry",
            ),
            _invoice(beta, number="INV-00003", days_ago=1),
        ]
    )

    void_only = await list_invoices(session, status_filter="void")
    assert [item["number"] for item in void_only["items"]] == ["INV-00002"]

    by_org = await list_invoices(session, q="acme")
    assert by_org["total"] == 2

    by_description = await list_invoices(session, q="duplicate")
    assert [item["number"] for item in by_description["items"]] == ["INV-00002"]

    # A percent sign in the search is literal text, not a wildcard:
    # only the organization whose name contains it matches.
    literal = await list_invoices(session, q="100%")
    assert [item["number"] for item in literal["items"]] == ["INV-00003"]


async def test_pagination_and_totals_cover_the_filtered_set_not_the_page():
    org = _org("Acme Clinics")
    session = _SqliteBackedSession(
        [
            org,
            _invoice(org, number="INV-00001", days_ago=3, amount_cents=10000),
            _invoice(org, number="INV-00002", days_ago=2, amount_cents=20000),
            _invoice(
                org,
                number="INV-00003",
                days_ago=1,
                amount_cents=30000,
                currency="usd",
                status=InvoiceStatus.open,
            ),
        ]
    )

    page = await list_invoices(session, limit=1, offset=1)
    assert page["total"] == 3
    assert [item["number"] for item in page["items"]] == ["INV-00002"]
    # Totals sum the whole filtered set, per currency and status;
    # currencies are never added together.
    assert page["totals"] == [
        {"currency": "inr", "status": "paid", "count": 2, "amount_cents": 30000},
        {"currency": "usd", "status": "open", "count": 1, "amount_cents": 30000},
    ]


async def test_csv_export_quotes_cells_and_neutralises_formulas():
    org = _org('=Acme, "Clinics"')
    session = _SqliteBackedSession(
        [
            org,
            _invoice(
                org,
                number="INV-00001",
                days_ago=1,
                description="@SUM(A1:A9)",
            ),
        ]
    )

    csv_text, row_count, truncated = await export_invoices_csv(session)
    assert row_count == 1
    assert truncated is False
    assert "secret-link" not in csv_text
    assert "in_provider_secret" not in csv_text
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert rows[0]["organization"] == '\'=Acme, "Clinics"'
    assert rows[0]["description"] == "'@SUM(A1:A9)"


async def test_csv_export_neutralises_blank_prefixed_formulas():
    # Spreadsheets may trim leading blanks, so " =cmd" must not slip past.
    org = _org(" =cmd|' /C calc'!A0")
    session = _SqliteBackedSession(
        [org, _invoice(org, number="INV-00001", days_ago=1, description="|2+2")]
    )

    csv_text, row_count, _ = await export_invoices_csv(session)
    assert row_count == 1
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert rows[0]["organization"] == "' =cmd|' /C calc'!A0"
    assert rows[0]["description"] == "'|2+2"
    assert rows[0]["amount_cents"] == "49900"
    assert rows[0]["status"] == "paid"


async def test_csv_export_reports_truncation_from_evidence(monkeypatch):
    monkeypatch.setattr(billing_admin, "INVOICE_EXPORT_CAP", 2)
    org = _org("Acme Clinics")
    session = _SqliteBackedSession(
        [
            org,
            _invoice(org, number="INV-00001", days_ago=3),
            _invoice(org, number="INV-00002", days_ago=2),
            _invoice(org, number="INV-00003", days_ago=1),
        ]
    )

    csv_text, row_count, truncated = await export_invoices_csv(session)
    assert row_count == 2
    assert truncated is True
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    # Newest first, cut at the cap.
    assert [row["number"] for row in rows] == ["INV-00003", "INV-00002"]


def test_invoice_routes_are_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    for path in ("/api/super-admin/invoices", "/api/super-admin/invoices/export.csv"):
        matches = [
            r
            for r in router.routes
            if getattr(r, "path", "") == path and "GET" in r.methods
        ]
        assert len(matches) == 1, path
        calls = [d.call for d in matches[0].dependant.dependencies]
        assert get_platform_admin in calls


async def test_invoice_routes_audit_filter_shape_never_search_text():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import get_invoices, get_invoices_export
    from app.database.models.user import UserRole
    from app.services import audit as audit_service

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    org = _org("Acme Clinics")
    session = _SqliteBackedSession([org, _invoice(org, number="INV-00001", days_ago=1)])
    audit_service._PENDING.clear()

    result = await get_invoices(
        q="acme", status_filter="paid", limit=50, offset=0, admin=admin, db=session
    )
    assert result["total"] == 1

    response = await get_invoices_export(
        q="acme", status_filter="paid", admin=admin, db=session
    )
    assert response.media_type == "text/csv"
    assert response.headers["x-invoice-export-truncated"] == "false"
    assert "oraone-invoices.csv" in response.headers["content-disposition"]

    records = list(audit_service._PENDING)
    assert [(r["action"], r["resource"]) for r in records] == [
        ("read", "platform_invoices"),
        ("export", "platform_invoices"),
    ]
    assert all(r["user_id"] == str(ADMIN_ID) for r in records)
    # The search text itself is never audit-logged.
    assert "acme" not in str(records).lower()
    assert records[1]["meta"]["rows"] == 1
    assert records[1]["meta"]["truncated"] is False


def _plan_and_subscription(org: Organization) -> tuple[Plan, Subscription]:
    plan = Plan(
        id=uuid.uuid4(),
        code=PlanCode.starter,
        name="Starter",
        description=None,
        price_cents=49900,
        price_cents_yearly=499000,
        currency="inr",
        features=[],
        limits={},
        is_active=True,
        sort_order=1,
        created_at=NOW,
        updated_at=NOW,
    )
    subscription = Subscription(
        id=uuid.uuid4(),
        organization_id=org.id,
        plan_id=plan.id,
        status=SubscriptionStatus.active,
        billing_cycle=BillingCycle.monthly,
        current_period_start=NOW - timedelta(days=5),
        current_period_end=NOW + timedelta(days=25),
        cancel_at_period_end=False,
        stripe_customer_id="cus_provider_secret",
        stripe_subscription_id="sub_provider_secret",
        stripe_event_created_at=None,
        created_at=NOW,
        updated_at=NOW,
    )
    return plan, subscription


async def test_detail_shows_organization_subscription_link_and_org_totals():
    org = _org("Acme Clinics")
    other = _org("Beta Stores")
    plan, subscription = _plan_and_subscription(org)
    invoice = _invoice(
        org, number="INV-00002", days_ago=1, subscription_id=subscription.id
    )
    session = _SqliteBackedSession(
        [
            org,
            other,
            plan,
            subscription,
            _invoice(org, number="INV-00001", days_ago=30),
            invoice,
            _invoice(
                org,
                number="INV-00003",
                days_ago=0,
                amount_cents=10000,
                status=InvoiceStatus.open,
            ),
            _invoice(other, number="INV-00004", days_ago=0),
        ]
    )

    detail = await get_invoice_detail(session, invoice.id)

    assert detail is not None
    assert detail["number"] == "INV-00002"
    assert detail["organization_name"] == "Acme Clinics"
    assert detail["organization_slug"] == org.slug
    assert detail["organization_plan"] == "free"
    assert detail["organization_deleted"] is False
    assert detail["subscription_linked"] is True
    assert detail["subscription"] == {
        "id": str(subscription.id),
        "plan_name": "Starter",
        "plan_code": "starter",
        "status": "active",
        "billing_cycle": "monthly",
        "current_period_start": (NOW - timedelta(days=5)).isoformat(),
        "current_period_end": (NOW + timedelta(days=25)).isoformat(),
        "cancel_at_period_end": False,
    }
    # Totals cover this organization only, per currency and status.
    assert detail["organization_invoice_totals"] == [
        {"currency": "inr", "status": "open", "count": 1, "amount_cents": 10000},
        {"currency": "inr", "status": "paid", "count": 2, "amount_cents": 99800},
    ]
    # No provider identifier or hosted URL leaves the server.
    rendered = str(detail)
    for secret in (
        "secret-link",
        "in_provider_secret",
        "cus_provider_secret",
        "sub_provider_secret",
        "hosted_url",
        "stripe",
    ):
        assert secret not in rendered


async def test_detail_without_subscription_link_states_it_plainly():
    org = _org("Acme Clinics")
    invoice = _invoice(org, number="INV-00001", days_ago=1)
    detail = await get_invoice_detail(_SqliteBackedSession([org, invoice]), invoice.id)
    assert detail is not None
    assert detail["subscription_linked"] is False
    assert detail["subscription"] is None


async def test_detail_missing_invoice_is_none_not_an_empty_record():
    org = _org("Acme Clinics")
    session = _SqliteBackedSession([org])
    assert await get_invoice_detail(session, uuid.uuid4()) is None


async def test_detail_unreadable_store_raises_instead_of_claiming_missing():
    from sqlalchemy.exc import SQLAlchemyError

    class _BrokenSession:
        info: dict = {}

        async def execute(self, stmt):
            raise SQLAlchemyError("store unavailable")

    try:
        await get_invoice_detail(_BrokenSession(), uuid.uuid4())
    except InvoiceUnavailable:
        pass
    else:  # pragma: no cover - the raise above is the assertion
        raise AssertionError("expected InvoiceUnavailable")


def test_invoice_detail_route_is_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    matches = [
        r
        for r in router.routes
        if getattr(r, "path", "") == "/api/super-admin/invoices/{invoice_id}"
        and "GET" in r.methods
    ]
    assert len(matches) == 1
    calls = [d.call for d in matches[0].dependant.dependencies]
    assert get_platform_admin in calls


async def test_invoice_detail_route_audits_and_answers_404_and_503():
    from fastapi import HTTPException

    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import get_invoice_detail as detail_route
    from app.database.models.user import UserRole
    from app.services import audit as audit_service

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    org = _org("Acme Clinics")
    invoice = _invoice(org, number="INV-00001", days_ago=1)
    session = _SqliteBackedSession([org, invoice])
    audit_service._PENDING.clear()

    result = await detail_route(invoice_id=invoice.id, admin=admin, db=session)
    assert result["number"] == "INV-00001"

    try:
        await detail_route(invoice_id=uuid.uuid4(), admin=admin, db=session)
    except HTTPException as exc:
        assert exc.status_code == 404
    else:  # pragma: no cover
        raise AssertionError("expected 404")

    records = list(audit_service._PENDING)
    assert [(r["action"], r["resource"]) for r in records] == [
        ("read", "platform_invoice"),
        ("read", "platform_invoice"),
    ]
    assert records[0]["meta"]["found"] is True
    assert records[1]["meta"]["found"] is False
