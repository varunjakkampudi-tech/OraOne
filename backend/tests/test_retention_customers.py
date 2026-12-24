"""Customer retention list derived from leads/conversations/bookings.

The list folds records the business already has into identified
customers. It must never invent a customer, merge two different people,
count one visit twice, or suggest reaching out to someone who asked not
to be contacted — and it never sends anything.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Optional

import pytest
from fastapi import HTTPException

from app.api.retention import routes as retention_routes
from app.core.permissions import Permission
from app.database.models.lead import LeadStatus
from app.middleware.project_context import ProjectContext
from app.services import retention

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
PROJECT = uuid.UUID("22222222-2222-2222-2222-222222222222")
USER = uuid.UUID("44444444-4444-4444-4444-444444444444")

PCTX = ProjectContext(
    user_id=USER,
    organization_id=ORG,
    membership_role="owner",
    project_id=PROJECT,
    project_slug="main",
    is_default_project=True,
)


@dataclass
class FakeLead:
    id: uuid.UUID
    conversation_id: Optional[uuid.UUID] = None
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    status: LeadStatus = LeadStatus.won
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


@dataclass
class FakeConversation:
    id: uuid.UUID
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None
    started_at: Optional[datetime] = None
    last_message_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


@dataclass
class FakeBooking:
    id: uuid.UUID
    lead_id: Optional[uuid.UUID] = None
    conversation_id: Optional[uuid.UUID] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    service_name: str = "Haircut"
    status: str = "confirmed"
    preferred_at: Optional[datetime] = None
    scheduled_at: Optional[datetime] = None
    status_changed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


def lead(days_ago: float = 1, **kwargs) -> FakeLead:
    kwargs.setdefault("id", uuid.uuid4())
    kwargs.setdefault("email", "asha@example.com")
    moment = NOW - timedelta(days=days_ago)
    kwargs.setdefault("created_at", moment)
    kwargs.setdefault("updated_at", moment)
    return FakeLead(**kwargs)


def conversation(days_ago: float = 1, **kwargs) -> FakeConversation:
    kwargs.setdefault("id", uuid.uuid4())
    moment = NOW - timedelta(days=days_ago)
    kwargs.setdefault("started_at", moment)
    kwargs.setdefault("last_message_at", moment)
    kwargs.setdefault("created_at", moment)
    kwargs.setdefault("updated_at", moment)
    return FakeConversation(**kwargs)


def booking(days_ago: float = 1, **kwargs) -> FakeBooking:
    kwargs.setdefault("id", uuid.uuid4())
    kwargs.setdefault("contact_email", "asha@example.com")
    moment = NOW - timedelta(days=days_ago)
    kwargs.setdefault("created_at", moment)
    kwargs.setdefault("updated_at", moment)
    return FakeBooking(**kwargs)


def fold(leads=(), conversations=(), bookings=(), **kwargs):
    return retention.retention_customers(
        list(leads), list(conversations), list(bookings), now=NOW, **kwargs
    )


# ── identity folding ─────────────────────────────────────────────────


def test_lead_conversation_and_booking_fold_into_one_customer() -> None:
    conv = conversation(days_ago=90, customer_name="Asha")
    row = lead(
        days_ago=90,
        conversation_id=conv.id,
        name="Asha Rao",
        phone="+91 98765 43210",
    )
    # The booking carries only the phone; the stored lead link and the
    # shared phone digits still join it to the same customer.
    request = booking(
        days_ago=80,
        lead_id=row.id,
        conversation_id=conv.id,
        contact_email=None,
        contact_phone="+919876543210",
        service_name="Facial",
    )
    result = fold([row], [conv], [request])

    assert result.counts == {"all": 1, "inactive": 1, "repeat": 0, "recent": 0}
    customer = result.customers[0]
    assert customer.customer_key == "email:asha@example.com"
    assert customer.name == "Asha Rao"
    assert customer.lead_count == 1
    assert customer.conversation_count == 1
    assert customer.booking_request_count == 1
    assert customer.confirmed_booking_count == 1
    # Lead + booking inside the conversation are that one visit.
    assert customer.visit_count == 1
    assert customer.last_service_name == "Facial"
    assert customer.days_since_last_activity == 80
    assert customer.lead_ids == (row.id,)
    assert customer.conversation_ids == (conv.id,)
    assert customer.booking_request_ids == (request.id,)


def test_same_timestamp_form_name_beats_chat_display_name() -> None:
    # Regression: lead and conversation share a timestamp, and the
    # conversation id sorts after the lead id. The winner must be the
    # deliberate form name, not whichever random UUID sorts last.
    conv = conversation(
        days_ago=90,
        id=uuid.UUID("ffffffff-ffff-ffff-ffff-ffffffffffff"),
        customer_name="Asha",
    )
    row = lead(
        days_ago=90,
        id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        conversation_id=conv.id,
        name="Asha Rao",
    )
    assert fold([row], [conv]).customers[0].name == "Asha Rao"


def test_different_people_are_not_merged_and_anonymous_rows_are_left_out() -> None:
    asha = lead(email="asha@example.com")
    bala = lead(email="bala@example.com", phone="+919111122222")
    anonymous_lead = lead(email=None, phone=None)
    anonymous_chat = conversation(customer_name="Visitor")
    result = fold([asha, bala, anonymous_lead], [anonymous_chat])

    assert result.counts["all"] == 2
    assert {c.email for c in result.customers} == {
        "asha@example.com",
        "bala@example.com",
    }


def test_most_recent_contact_details_win() -> None:
    old = lead(days_ago=100, name="Old Name", phone="+919000000001")
    new = booking(days_ago=2, contact_name="New Name", contact_phone="+919000000002")
    customer = fold([old], bookings=[new]).customers[0]
    assert customer.name == "New Name"
    assert customer.phone == "+919000000002"
    assert customer.first_seen_at == NOW - timedelta(days=100)
    assert customer.last_activity_at == NOW - timedelta(days=2)


def test_future_preferred_time_is_not_activity() -> None:
    request = booking(
        days_ago=90,
        status="requested",
        preferred_at=NOW + timedelta(days=1),
    )
    customer = fold(bookings=[request]).customers[0]
    assert customer.days_since_last_activity == 90
    assert customer.segments == ("inactive",)
    assert customer.next_action == "reply_to_booking_request"


# ── segments, counts, ordering ───────────────────────────────────────


def test_segment_boundaries_and_repeat_definition() -> None:
    recent_edge = lead(email="recent@example.com", days_ago=30)
    middle = lead(email="middle@example.com", days_ago=31)
    inactive_edge = lead(email="inactive@example.com", days_ago=60)
    repeat_bookings = [
        booking(days_ago=5, contact_email="repeat@example.com"),
        booking(days_ago=40, contact_email="repeat@example.com"),
    ]
    result = fold([recent_edge, middle, inactive_edge], bookings=repeat_bookings)

    assert result.counts == {"all": 4, "inactive": 1, "repeat": 1, "recent": 2}
    by_email = {c.email: c for c in result.customers}
    assert by_email["recent@example.com"].segments == ("recent",)
    assert by_email["middle@example.com"].segments == ()
    assert by_email["inactive@example.com"].segments == ("inactive",)
    repeat = by_email["repeat@example.com"]
    assert set(repeat.segments) == {"repeat", "recent"}
    assert repeat.visit_count == 2
    assert repeat.booking_request_count == 2


def test_segment_filter_counts_total_and_inactive_order() -> None:
    quiet_longer = lead(email="longer@example.com", days_ago=120)
    quiet = lead(email="quiet@example.com", days_ago=70)
    fresh = lead(email="fresh@example.com", days_ago=1)
    result = fold([quiet, fresh, quiet_longer], segment="inactive", limit=1)

    assert result.counts == {"all": 3, "inactive": 2, "repeat": 0, "recent": 1}
    assert result.total == 2
    # Longest quiet first, and the limit applies after ordering.
    assert [c.email for c in result.customers] == ["longer@example.com"]


def test_empty_sources_and_invalid_segment() -> None:
    result = fold()
    assert result.customers == []
    assert result.total == 0
    assert result.counts == {"all": 0, "inactive": 0, "repeat": 0, "recent": 0}
    with pytest.raises(ValueError, match="Invalid segment"):
        fold(segment="vip")


# ── suggested next action ────────────────────────────────────────────


def test_next_action_priority() -> None:
    open_request = fold(bookings=[booking(status="requested")]).customers[0]
    assert open_request.next_action == "reply_to_booking_request"

    upcoming = fold(bookings=[booking(scheduled_at=NOW + timedelta(days=2))]).customers[
        0
    ]
    assert upcoming.next_action == "prepare_for_visit"

    lost = fold([lead(status=LeadStatus.lost, days_ago=90)]).customers[0]
    assert lost.next_action == "no_action"

    quiet = fold([lead(days_ago=75)]).customers[0]
    assert quiet.next_action == "win_back"
    assert "75 days" in quiet.next_action_text

    open_lead = fold([lead(status=LeadStatus.new, days_ago=1)]).customers[0]
    assert open_lead.next_action == "follow_up_enquiry"

    repeat = fold(bookings=[booking(days_ago=3), booking(days_ago=20)]).customers[0]
    assert repeat.next_action == "thank_repeat_customer"

    fresh = fold([lead(days_ago=1)]).customers[0]
    assert fresh.next_action == "check_in_recent"


def test_do_not_contact_overrides_every_reach_out_suggestion() -> None:
    request = booking(
        status="requested",
        contact_email=None,
        contact_phone="+91 98765 43210",
    )
    customer = fold(
        bookings=[request],
        do_not_contact={"+919876543210": {"all"}},
    ).customers[0]
    assert customer.do_not_contact is True
    assert customer.next_action == "do_not_contact"
    assert "Do not contact" in customer.next_action_text

    # A channel-only block is reported, not treated as a full opt-out.
    email_only = fold(
        [lead(days_ago=90)],
        do_not_contact={"asha@example.com": {"email"}},
    ).customers[0]
    assert email_only.do_not_contact is False
    assert email_only.do_not_contact_channels == ("email",)
    assert email_only.next_action == "win_back"


# ── route: scoping, permission, truncation ───────────────────────────


class FakeSession:
    """Returns seeded rows per table and records every statement."""

    def __init__(self, *, leads=(), conversations=(), bookings=(), dnc=()):
        self.rows = {
            "leads": list(leads),
            "conversations": list(conversations),
            "booking_requests": list(bookings),
        }
        self.dnc = list(dnc)
        self.statements: list = []

    async def scalars(self, stmt):
        self.statements.append(stmt)
        sql = str(stmt)
        for table, rows in self.rows.items():
            if f"FROM {table}" in sql:
                return SimpleNamespace(all=lambda rows=rows: list(rows))
        raise AssertionError(f"unexpected query: {sql}")

    async def execute(self, stmt):
        self.statements.append(stmt)
        return SimpleNamespace(all=lambda: list(self.dnc))


async def test_route_is_org_project_scoped_and_applies_do_not_contact() -> None:
    row = lead(days_ago=90, phone="+919876543210")
    session = FakeSession(
        leads=[row],
        dnc=[("+919876543210", "all")],
    )
    result = await retention_routes.retention_customers(
        segment="inactive", limit=100, _=None, pctx=PCTX, session=session
    )

    assert result.segment == "inactive"
    assert result.total == 1
    assert result.counts.all == 1
    assert result.truncated is False
    assert result.customers[0].do_not_contact is True
    assert result.customers[0].next_action == "do_not_contact"

    source_sql = [str(stmt) for stmt in session.statements[:3]]
    for sql in source_sql:
        assert "organization_id" in sql
        assert "project_id" in sql
    # Soft-deleted leads/conversations and the team's own chat threads
    # (owner set) stay out of the customer list.
    assert "deleted_at IS NULL" in source_sql[0]
    assert "deleted_at IS NULL" in source_sql[1]
    assert "user_id IS NULL" in source_sql[1]
    for stmt in session.statements[:3]:
        params = set(stmt.compile().params.values())
        assert ORG in params
        assert PROJECT in params
    # The do-not-contact lookup is organization-scoped too.
    assert ORG in list(session.statements[3].compile().params.values())


async def test_route_rejects_invalid_segment_and_reports_truncation(
    monkeypatch,
) -> None:
    with pytest.raises(HTTPException) as exc:
        await retention_routes.retention_customers(
            segment="vip", limit=100, _=None, pctx=PCTX, session=FakeSession()
        )
    assert exc.value.status_code == 422

    monkeypatch.setattr(retention_routes, "_SOURCE_CAP", 1)
    session = FakeSession(
        leads=[
            lead(email="one@example.com"),
            lead(email="two@example.com"),
        ]
    )
    result = await retention_routes.retention_customers(
        segment=None, limit=100, _=None, pctx=PCTX, session=session
    )
    assert result.truncated is True
    assert result.counts.all == 1


def test_route_requires_leads_read_permission() -> None:
    found = {}
    for route in retention_routes.router.routes:
        permissions = set()
        for dep in route.dependant.dependencies:
            for cell in dep.call.__closure__ or ():
                if isinstance(cell.cell_contents, str):
                    permissions.add(cell.cell_contents)
        for method in route.methods or set():
            found[(method, route.path)] = permissions
    assert Permission.LEADS_READ in found[("GET", "/api/retention/customers")]
