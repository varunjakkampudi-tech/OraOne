"""Lead follow-up queue + multilingual lead scoring.

The queue tells the team who to contact next; it never sends anything.
Tenglish/Hinglish and Telugu/Hindi buying intent must score like the
equivalent English, or the hottest local enquiries look cold.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.database.models.lead import LeadStatus, LeadTemperature
from app.schemas.leads import LeadUpdate
from app.services import lead_followup
from app.services.lead_service import score_lead

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


@dataclass
class FakeLead:
    status: LeadStatus = LeadStatus.new
    temperature: LeadTemperature = LeadTemperature.hot
    score: int = 80
    email: Optional[str] = None
    phone: Optional[str] = "+919876543210"
    created_at: Optional[datetime] = None
    extra: dict[str, Any] = field(default_factory=dict)
    id: str = ""


def lead(**kwargs: Any) -> FakeLead:
    kwargs.setdefault("created_at", NOW - timedelta(hours=1))
    return FakeLead(**kwargs)


# ── derived response targets ─────────────────────────────────────────


def test_hot_new_lead_due_within_four_hours_then_call_now() -> None:
    fresh = lead()
    state = lead_followup.follow_up_for(fresh, now=NOW)
    assert state.next_follow_up_at == fresh.created_at + timedelta(hours=4)
    assert state.due is False
    assert state.action == "follow_up"
    assert state.reason == "hot_new"

    stale = lead(created_at=NOW - timedelta(hours=9))
    state = lead_followup.follow_up_for(stale, now=NOW)
    assert state.due is True
    assert state.overdue_hours == 5.0
    assert state.action == "call_now"


def test_warm_and_cold_targets_are_longer() -> None:
    warm = lead(temperature=LeadTemperature.warm, created_at=NOW)
    cold = lead(temperature=LeadTemperature.cold, created_at=NOW)
    assert lead_followup.follow_up_for(warm, now=NOW).next_follow_up_at == (
        NOW + timedelta(hours=24)
    )
    assert lead_followup.follow_up_for(cold, now=NOW).next_follow_up_at == (
        NOW + timedelta(hours=72)
    )


def test_qualified_lead_without_phone_is_follow_up_not_call() -> None:
    row = lead(
        status=LeadStatus.qualified,
        phone=None,
        email="owner@example.com",
        created_at=NOW - timedelta(days=2),
    )
    state = lead_followup.follow_up_for(row, now=NOW)
    assert state.due is True
    assert state.action == "follow_up"
    assert state.reason == "qualified"


def test_closed_and_uncontactable_leads_have_no_follow_up() -> None:
    for status in (LeadStatus.won, LeadStatus.lost):
        state = lead_followup.follow_up_for(lead(status=status), now=NOW)
        assert (state.action, state.reason, state.next_follow_up_at) == (
            "none",
            "closed",
            None,
        )
    state = lead_followup.follow_up_for(lead(phone=None, email=None), now=NOW)
    assert (state.action, state.reason, state.due) == (
        "ask_contact",
        "no_contact",
        False,
    )


def test_staff_set_time_wins_and_junk_value_is_ignored() -> None:
    snoozed = lead(
        created_at=NOW - timedelta(days=3),
        extra={"next_follow_up_at": (NOW + timedelta(days=1)).isoformat()},
    )
    state = lead_followup.follow_up_for(snoozed, now=NOW)
    assert state.explicit is True
    assert state.due is False
    assert state.reason == "explicit"

    junk = lead(extra={"next_follow_up_at": "tomorrow morning"})
    state = lead_followup.follow_up_for(junk, now=NOW)
    assert state.explicit is False
    assert state.reason == "hot_new"


def test_saved_value_round_trip_and_clear() -> None:
    saved = lead_followup.saved_follow_up_value(NOW)
    assert lead_followup.parse_saved_follow_up({"next_follow_up_at": saved}) == NOW
    assert lead_followup.saved_follow_up_value(None) is None
    # Explicit null in a PATCH payload is distinguishable from omitting it.
    assert "next_follow_up_at" in LeadUpdate(next_follow_up_at=None).model_fields_set
    assert "next_follow_up_at" not in LeadUpdate().model_fields_set


def test_queue_orders_due_hot_first_and_skips_closed() -> None:
    overdue_warm = lead(
        temperature=LeadTemperature.warm,
        score=50,
        created_at=NOW - timedelta(hours=30),
    )
    overdue_hot = lead(created_at=NOW - timedelta(hours=10))
    upcoming = lead(created_at=NOW)
    closed = lead(status=LeadStatus.won, created_at=NOW - timedelta(days=9))
    no_contact = lead(phone=None, email=None, created_at=NOW - timedelta(days=9))

    queue = lead_followup.follow_up_queue(
        [upcoming, closed, overdue_warm, no_contact, overdue_hot], now=NOW
    )
    assert [row for row, _ in queue] == [overdue_hot, overdue_warm, upcoming]

    due = lead_followup.follow_up_queue(
        [upcoming, overdue_warm, overdue_hot], now=NOW, due_only=True
    )
    assert [row for row, _ in due] == [overdue_hot, overdue_warm]


def test_queue_order_is_stable_for_equally_urgent_leads() -> None:
    # Identical urgency: order must not depend on fetch order.
    first = lead(created_at=NOW - timedelta(hours=10))
    second = lead(created_at=NOW - timedelta(hours=10))
    first.id = "00000000-0000-0000-0000-000000000001"
    second.id = "00000000-0000-0000-0000-000000000002"
    forward = lead_followup.follow_up_queue([first, second], now=NOW)
    backward = lead_followup.follow_up_queue([second, first], now=NOW)
    assert [row for row, _ in forward] == [first, second]
    assert [row for row, _ in backward] == [first, second]


def test_follow_ups_route_is_not_captured_by_lead_id() -> None:
    from app.api.leads.routes import router

    paths = [getattr(route, "path", "") for route in router.routes]
    assert paths.index("/api/leads/follow-ups") < paths.index("/api/leads/{lead_id}")


# ── multilingual scoring ─────────────────────────────────────────────


def test_tenglish_buying_intent_scores_hot() -> None:
    score, temp = score_lead(
        email=None,
        phone="+919876543210",
        company=None,
        intent=None,
        message="Sir, appointment kavali, rate entha avuthundi?",
    )
    assert temp is LeadTemperature.hot
    assert score >= 70


def test_hinglish_and_script_intent_score_hot() -> None:
    for message in (
        "Mujhe booking karna hai, kitna padega?",
        "నాకు బుకింగ్ కావాలి, ధర ఎంత?",
        "मुझे बुकिंग चाहिए, कीमत कितनी है?",
    ):
        _, temp = score_lead(
            email="a@example.com",
            phone="+919876543210",
            company=None,
            intent=None,
            message=message,
        )
        assert temp is LeadTemperature.hot, message


def test_casual_want_is_warm_not_hot() -> None:
    _, temp = score_lead(
        email=None,
        phone="+919876543210",
        company=None,
        intent=None,
        message="Details cheppandi, naku information kavali",
    )
    assert temp is LeadTemperature.warm
