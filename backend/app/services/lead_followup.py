"""Lead follow-up queue — who the owner should contact next, and when.

Capturing a lead is only half the job: a hot enquiry that nobody calls
back within a few hours is usually lost. This module turns the leads a
business already has into one honest next-action queue, with no provider
or channel dependency — it never sends anything, it only tells the team
who is due and what to do next.

Rules (deterministic, no model call):

- Won/lost leads need no follow-up.
- A lead with no phone and no email cannot be contacted yet; the next
  action is to ask for contact details in the conversation.
- An explicit ``next_follow_up_at`` saved on the lead (``extra`` JSON)
  always wins over the derived time, so staff can snooze or bring a
  follow-up forward.
- Otherwise the due time is derived from when the lead arrived and how
  warm it is: hot/new within 4 hours, qualified within 24 hours,
  warm/new and contacted within 24–48 hours, cold/new within 72 hours.

The queue order is: due first (most overdue, then hottest, then highest
score), then upcoming by due time. Everything here is pure — callers
pass ``now`` — so the behaviour is unit-testable without a database.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Protocol, TypeVar

EXTRA_KEY = "next_follow_up_at"

# Derived response targets, in hours from lead creation.
_SLA_HOURS: dict[tuple[str, str], int] = {
    ("new", "hot"): 4,
    ("new", "warm"): 24,
    ("new", "cold"): 72,
    ("contacted", "hot"): 24,
    ("contacted", "warm"): 48,
    ("contacted", "cold"): 72,
    ("qualified", "hot"): 24,
    ("qualified", "warm"): 24,
    ("qualified", "cold"): 48,
}
_DEFAULT_SLA_HOURS = 48
_CLOSED = ("won", "lost")
_TEMPERATURE_RANK = {"hot": 0, "warm": 1, "cold": 2}


LeadT = TypeVar("LeadT", bound="LeadLike")


class LeadLike(Protocol):
    @property
    def status(self) -> Any: ...
    @property
    def temperature(self) -> Any: ...
    @property
    def score(self) -> int: ...
    @property
    def email(self) -> Optional[str]: ...
    @property
    def phone(self) -> Optional[str]: ...
    @property
    def created_at(self) -> Optional[datetime]: ...
    @property
    def extra(self) -> Optional[dict[str, Any]]: ...


@dataclass(frozen=True)
class FollowUp:
    """Next action for one lead. ``action`` is a stable machine code."""

    next_follow_up_at: Optional[datetime]
    due: bool
    overdue_hours: float
    # call_now | follow_up | ask_contact | none
    action: str
    # explicit | hot_new | qualified | contacted | warm_new | cold_new |
    # no_contact | closed
    reason: str
    explicit: bool = False


def _value(raw: Any) -> str:
    """Enum or plain string → its lowercase string value."""
    return str(getattr(raw, "value", raw) or "").strip().lower()


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def parse_saved_follow_up(extra: Optional[dict[str, Any]]) -> Optional[datetime]:
    """Read a staff-set follow-up time from ``extra``; junk reads as unset."""
    raw = (extra or {}).get(EXTRA_KEY)
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return _aware(datetime.fromisoformat(raw.strip()))
    except ValueError:
        return None


def saved_follow_up_value(value: Optional[datetime]) -> Optional[str]:
    """Serialise a staff-set follow-up time for ``extra`` (UTC ISO)."""
    if value is None:
        return None
    return _aware(value).astimezone(timezone.utc).isoformat()


def _reason_for(status: str, temperature: str) -> str:
    if status == "qualified":
        return "qualified"
    if status == "contacted":
        return "contacted"
    return f"{temperature}_new" if temperature in _TEMPERATURE_RANK else "warm_new"


def follow_up_for(lead: LeadLike, *, now: Optional[datetime] = None) -> FollowUp:
    """Next action for ``lead`` at ``now`` (default: current UTC time)."""
    moment = _aware(now or datetime.now(timezone.utc))
    status = _value(lead.status)
    temperature = _value(lead.temperature)

    if status in _CLOSED:
        return FollowUp(None, False, 0.0, "none", "closed")

    if not (lead.phone or lead.email):
        # Nothing to call or write to yet — never promise a follow-up
        # the team cannot make.
        return FollowUp(None, False, 0.0, "ask_contact", "no_contact")

    saved = parse_saved_follow_up(lead.extra)
    if saved is not None:
        due_at, reason, explicit = saved, "explicit", True
    else:
        created = _aware(lead.created_at) if lead.created_at else moment
        hours = _SLA_HOURS.get((status, temperature), _DEFAULT_SLA_HOURS)
        due_at = created + timedelta(hours=hours)
        reason, explicit = _reason_for(status, temperature), False

    overdue = max(0.0, (moment - due_at).total_seconds() / 3600)
    due = moment >= due_at
    if not due:
        action = "follow_up"
    elif lead.phone and (temperature == "hot" or status == "qualified"):
        action = "call_now"
    else:
        action = "follow_up"
    return FollowUp(due_at, due, round(overdue, 2), action, reason, explicit)


def queue_sort_key(lead: LeadLike, follow_up: FollowUp) -> tuple:
    """Due first (most overdue, hottest, highest score), then upcoming."""
    temperature = _value(lead.temperature)
    due_at = follow_up.next_follow_up_at
    created_at = getattr(lead, "created_at", None)
    return (
        0 if follow_up.due else 1,
        -follow_up.overdue_hours if follow_up.due else 0.0,
        _TEMPERATURE_RANK.get(temperature, 1),
        -(lead.score or 0),
        due_at.timestamp() if due_at else float("inf"),
        # Final tie-breaks: without them, equally urgent leads keep
        # whatever order the caller fetched them in, so the queue (and
        # who gets contacted first) varies with fetch order.
        _aware(created_at).timestamp() if created_at else float("inf"),
        str(getattr(lead, "id", "") or ""),
    )


def follow_up_queue(
    leads: list[LeadT],
    *,
    now: Optional[datetime] = None,
    due_only: bool = False,
    limit: int = 100,
) -> list[tuple[LeadT, FollowUp]]:
    """Open, contactable leads in the order the team should work them."""
    moment = _aware(now or datetime.now(timezone.utc))
    rows = [(lead, follow_up_for(lead, now=moment)) for lead in leads]
    rows = [
        row
        for row in rows
        if row[1].action in ("call_now", "follow_up") and (row[1].due or not due_only)
    ]
    rows.sort(key=lambda row: queue_sort_key(row[0], row[1]))
    return rows[: max(0, limit)]
