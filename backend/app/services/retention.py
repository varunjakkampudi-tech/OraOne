"""Customer retention list — who came back, who went quiet, what next.

A business already knows its customers through the records it has: leads,
conversations and booking requests. This module folds those three sources
into one customer list the team can work from, with no new table and no
invented data — every count is a count of real rows, and every date is a
date on a real row. Like the lead follow-up queue it only *suggests* the
next action in plain language; it never sends anything.

Identity: rows belong to the same customer when they share a normalised
email, a digits-only phone number, or an explicit link already stored on
the rows (a lead's conversation, a booking request's lead/conversation).
Merging is transitive, so a booking request that carries only a phone
still joins the lead that carries both phone and email. Rows with no
email and no phone cannot be identified or contacted, so they are left
out rather than guessed at.

Segments (a customer can be in more than one):

- ``recent``   — last activity within :data:`RECENT_DAYS` days.
- ``inactive`` — no activity for at least :data:`INACTIVE_DAYS` days.
- ``repeat``   — at least two visits or two booking requests. A visit is
  one conversation, or a lead / booking request that has no conversation;
  a lead captured inside a conversation does not count as a second visit.

Everything here is pure — callers pass ``now`` and the do-not-contact
scopes they loaded — so the behaviour is unit-testable without a database.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Optional, Protocol, Sequence

SEGMENTS = ("inactive", "repeat", "recent")
RECENT_DAYS = 30
INACTIVE_DAYS = 60

_OPEN_LEAD_STATUSES = ("new", "contacted", "qualified")


class LeadLike(Protocol):
    @property
    def id(self) -> uuid.UUID: ...
    @property
    def conversation_id(self) -> Optional[uuid.UUID]: ...
    @property
    def name(self) -> Optional[str]: ...
    @property
    def email(self) -> Optional[str]: ...
    @property
    def phone(self) -> Optional[str]: ...
    @property
    def status(self) -> Any: ...
    @property
    def created_at(self) -> Optional[datetime]: ...
    @property
    def updated_at(self) -> Optional[datetime]: ...


class ConversationLike(Protocol):
    @property
    def id(self) -> uuid.UUID: ...
    @property
    def customer_name(self) -> Optional[str]: ...
    @property
    def customer_email(self) -> Optional[str]: ...
    @property
    def customer_phone(self) -> Optional[str]: ...
    @property
    def started_at(self) -> Optional[datetime]: ...
    @property
    def last_message_at(self) -> Optional[datetime]: ...
    @property
    def created_at(self) -> Optional[datetime]: ...
    @property
    def updated_at(self) -> Optional[datetime]: ...


class BookingRequestLike(Protocol):
    @property
    def id(self) -> uuid.UUID: ...
    @property
    def lead_id(self) -> Optional[uuid.UUID]: ...
    @property
    def conversation_id(self) -> Optional[uuid.UUID]: ...
    @property
    def contact_name(self) -> Optional[str]: ...
    @property
    def contact_email(self) -> Optional[str]: ...
    @property
    def contact_phone(self) -> Optional[str]: ...
    @property
    def service_name(self) -> str: ...
    @property
    def status(self) -> str: ...
    @property
    def preferred_at(self) -> Optional[datetime]: ...
    @property
    def scheduled_at(self) -> Optional[datetime]: ...
    @property
    def status_changed_at(self) -> Optional[datetime]: ...
    @property
    def created_at(self) -> Optional[datetime]: ...
    @property
    def updated_at(self) -> Optional[datetime]: ...


@dataclass(frozen=True)
class RetentionCustomer:
    """One identified customer, folded from their real records."""

    customer_key: str  # "email:<normalised>" or "phone:<digits>"
    name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    segments: tuple[str, ...]
    first_seen_at: datetime
    last_activity_at: datetime
    days_since_last_activity: int
    visit_count: int
    lead_count: int
    conversation_count: int
    booking_request_count: int
    confirmed_booking_count: int
    open_booking_request_count: int
    last_service_name: Optional[str]
    # Stable machine code + the same suggestion in plain language.
    next_action: str
    next_action_text: str
    do_not_contact: bool
    do_not_contact_channels: tuple[str, ...]
    lead_ids: tuple[uuid.UUID, ...]
    conversation_ids: tuple[uuid.UUID, ...]
    booking_request_ids: tuple[uuid.UUID, ...]


@dataclass(frozen=True)
class RetentionResult:
    customers: list[RetentionCustomer]  # segment-filtered, sorted, limited
    total: int  # customers matching the segment, before ``limit``
    counts: dict[str, int]  # all/inactive/repeat/recent, before filtering


# ─────────────────────────── normalisation ───────────────────────────


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _email_key(value: Optional[str]) -> Optional[str]:
    cleaned = (value or "").strip().lower()
    return cleaned if "@" in cleaned else None


def _phone_key(value: Optional[str]) -> Optional[str]:
    digits = re.sub(r"\D", "", value or "")
    return digits or None


def _value(raw: Any) -> str:
    """Enum or plain string → its lowercase string value."""
    return str(getattr(raw, "value", raw) or "").strip().lower()


def _clean(value: Optional[str]) -> Optional[str]:
    cleaned = (value or "").strip()
    return cleaned or None


# ─────────────────────────── row folding ─────────────────────────────


@dataclass
class _Record:
    """One source row, reduced to what retention needs."""

    kind: str  # lead | conversation | booking_request
    row_id: uuid.UUID
    name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    first_at: datetime
    last_at: datetime
    identity_keys: set[str] = field(default_factory=set)
    link_keys: set[str] = field(default_factory=set)
    lead_status: str = ""
    booking_status: str = ""
    service_name: Optional[str] = None
    visit_at: Optional[datetime] = None  # agreed/preferred booking time
    has_conversation: bool = False


# Tie-break when rows share a timestamp: a name/contact typed into a
# booking or lead form is more deliberate than a chat display name, so it
# wins. Sorting by row id alone made the winner depend on random UUIDs.
_KIND_PRIORITY = {"conversation": 0, "lead": 1, "booking_request": 2}


def _record_order(record: _Record) -> tuple:
    return (record.last_at, _KIND_PRIORITY.get(record.kind, 0), str(record.row_id))


def _identity_keys(email: Optional[str], phone: Optional[str]) -> set[str]:
    keys: set[str] = set()
    email_key = _email_key(email)
    if email_key:
        keys.add(f"email:{email_key}")
    phone_key = _phone_key(phone)
    if phone_key:
        keys.add(f"phone:{phone_key}")
    return keys


def _latest(*values: Optional[datetime]) -> Optional[datetime]:
    present = [_aware(v) for v in values if v is not None]
    return max(present) if present else None


def _earliest(*values: Optional[datetime]) -> Optional[datetime]:
    present = [_aware(v) for v in values if v is not None]
    return min(present) if present else None


def _records(
    leads: Sequence[LeadLike],
    conversations: Sequence[ConversationLike],
    booking_requests: Sequence[BookingRequestLike],
    *,
    now: datetime,
) -> list[_Record]:
    records: list[_Record] = []
    for lead in leads:
        records.append(
            _Record(
                kind="lead",
                row_id=lead.id,
                name=_clean(lead.name),
                email=_clean(lead.email),
                phone=_clean(lead.phone),
                first_at=_earliest(lead.created_at) or now,
                last_at=_latest(lead.updated_at, lead.created_at) or now,
                identity_keys=_identity_keys(lead.email, lead.phone),
                link_keys={f"lead:{lead.id}"}
                | (
                    {f"conversation:{lead.conversation_id}"}
                    if lead.conversation_id
                    else set()
                ),
                lead_status=_value(lead.status),
                has_conversation=lead.conversation_id is not None,
            )
        )
    for conversation in conversations:
        records.append(
            _Record(
                kind="conversation",
                row_id=conversation.id,
                name=_clean(conversation.customer_name),
                email=_clean(conversation.customer_email),
                phone=_clean(conversation.customer_phone),
                first_at=_earliest(conversation.started_at, conversation.created_at)
                or now,
                last_at=_latest(
                    conversation.last_message_at,
                    conversation.updated_at,
                    conversation.started_at,
                    conversation.created_at,
                )
                or now,
                identity_keys=_identity_keys(
                    conversation.customer_email, conversation.customer_phone
                ),
                link_keys={f"conversation:{conversation.id}"},
                has_conversation=True,
            )
        )
    for booking in booking_requests:
        records.append(
            _Record(
                kind="booking_request",
                row_id=booking.id,
                name=_clean(booking.contact_name),
                email=_clean(booking.contact_email),
                phone=_clean(booking.contact_phone),
                first_at=_earliest(booking.created_at) or now,
                # The preferred time is when they want the service, not
                # activity; only capture/status changes count as activity.
                last_at=_latest(
                    booking.status_changed_at, booking.updated_at, booking.created_at
                )
                or now,
                identity_keys=_identity_keys(
                    booking.contact_email, booking.contact_phone
                ),
                link_keys={f"booking_request:{booking.id}"}
                | ({f"lead:{booking.lead_id}"} if booking.lead_id else set())
                | (
                    {f"conversation:{booking.conversation_id}"}
                    if booking.conversation_id
                    else set()
                ),
                booking_status=_value(booking.status),
                service_name=_clean(booking.service_name),
                visit_at=_latest(booking.scheduled_at)
                or (
                    _aware(booking.preferred_at)
                    if booking.preferred_at is not None
                    else None
                ),
                has_conversation=booking.conversation_id is not None,
            )
        )
    return records


def _group(records: list[_Record]) -> list[list[_Record]]:
    """Union-find over shared identity keys and stored row links."""
    parent = list(range(len(records)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    seen: dict[str, int] = {}
    for index, record in enumerate(records):
        for key in record.identity_keys | record.link_keys:
            other = seen.get(key)
            if other is None:
                seen[key] = index
            else:
                union(index, other)

    groups: dict[int, list[_Record]] = {}
    for index, record in enumerate(records):
        groups.setdefault(find(index), []).append(record)
    # Only identified customers: at least one email or phone somewhere in
    # the group, so the team can actually reach them.
    return [
        group
        for group in groups.values()
        if any(record.identity_keys for record in group)
    ]


# ─────────────────────────── next action ─────────────────────────────


def _next_action(
    *,
    do_not_contact: bool,
    open_booking_requests: int,
    upcoming_confirmed_visit: bool,
    open_leads: int,
    all_leads_lost: bool,
    booking_requests: int,
    segments: tuple[str, ...],
    days_since: int,
) -> tuple[str, str]:
    """One plain-language suggestion. The team decides; nothing is sent."""
    if do_not_contact:
        return (
            "do_not_contact",
            "Do not contact this customer — they asked not to be contacted.",
        )
    if open_booking_requests:
        return (
            "reply_to_booking_request",
            "Reply to their booking request and confirm or decline it.",
        )
    if upcoming_confirmed_visit:
        return (
            "prepare_for_visit",
            "They have an upcoming confirmed booking — be ready for their visit.",
        )
    if all_leads_lost and not booking_requests:
        return (
            "no_action",
            "No action suggested — this enquiry was marked lost.",
        )
    if "inactive" in segments:
        return (
            "win_back",
            f"Reach out with a friendly check-in — they have not been in "
            f"touch for {days_since} days.",
        )
    if open_leads:
        return ("follow_up_enquiry", "Follow up on their enquiry.")
    if "repeat" in segments:
        return (
            "thank_repeat_customer",
            "Thank them for coming back and ask if they need anything else.",
        )
    if "recent" in segments:
        return (
            "check_in_recent",
            "Check they were happy and invite them back when they need you again.",
        )
    return ("check_in", "Reach out with a friendly check-in when you have a moment.")


def _customer(
    group: list[_Record],
    *,
    now: datetime,
    do_not_contact: Mapping[str, Iterable[str]],
) -> RetentionCustomer:
    ordered = sorted(group, key=_record_order)
    first_seen = min(record.first_at for record in group)
    last_activity = max(record.last_at for record in group)
    days_since = max(0, (now - last_activity).days)

    leads = [r for r in group if r.kind == "lead"]
    conversations = [r for r in group if r.kind == "conversation"]
    bookings = [r for r in group if r.kind == "booking_request"]
    # A lead/booking captured inside a conversation is part of that visit,
    # not a second one.
    visit_count = len(conversations) + sum(
        1 for r in leads + bookings if not r.has_conversation
    )

    segments: list[str] = []
    if days_since >= INACTIVE_DAYS:
        segments.append("inactive")
    if visit_count >= 2 or len(bookings) >= 2:
        segments.append("repeat")
    if days_since <= RECENT_DAYS:
        segments.append("recent")
    segment_tuple = tuple(segments)

    # Most recent non-empty value wins for each contact field.
    def latest_value(attribute: str) -> Optional[str]:
        for record in reversed(ordered):
            value = getattr(record, attribute)
            if value:
                return str(value)
        return None

    identity_keys = set().union(*(r.identity_keys for r in group))
    customer_key = sorted(
        identity_keys, key=lambda key: (not key.startswith("email:"), key)
    )[0]

    # Do-not-contact scopes are keyed by the stored normalised value
    # (lowercased email, phone with leading +); match on the same forms
    # the contact-policy service stores, plus the digits-only phone.
    scopes: set[str] = set()
    for record in group:
        candidates = {
            _email_key(record.email),
            _phone_key(record.phone),
            f"+{_phone_key(record.phone)}" if _phone_key(record.phone) else None,
        }
        for candidate in candidates:
            if candidate:
                scopes.update(do_not_contact.get(candidate, ()))
    blocked = "all" in scopes
    channels = tuple(sorted(scope for scope in scopes if scope != "all"))

    open_bookings = sum(1 for r in bookings if r.booking_status == "requested")
    upcoming_confirmed = any(
        r.booking_status == "confirmed" and r.visit_at is not None and r.visit_at >= now
        for r in bookings
    )
    action, action_text = _next_action(
        do_not_contact=blocked,
        open_booking_requests=open_bookings,
        upcoming_confirmed_visit=upcoming_confirmed,
        open_leads=sum(1 for r in leads if r.lead_status in _OPEN_LEAD_STATUSES),
        all_leads_lost=bool(leads) and all(r.lead_status == "lost" for r in leads),
        booking_requests=len(bookings),
        segments=segment_tuple,
        days_since=days_since,
    )

    last_service = None
    for record in reversed(ordered):
        if record.service_name:
            last_service = record.service_name
            break

    def ids(records: list[_Record]) -> tuple[uuid.UUID, ...]:
        return tuple(
            r.row_id for r in sorted(records, key=_record_order)
        )

    return RetentionCustomer(
        customer_key=customer_key,
        name=latest_value("name"),
        email=latest_value("email"),
        phone=latest_value("phone"),
        segments=segment_tuple,
        first_seen_at=first_seen,
        last_activity_at=last_activity,
        days_since_last_activity=days_since,
        visit_count=visit_count,
        lead_count=len(leads),
        conversation_count=len(conversations),
        booking_request_count=len(bookings),
        confirmed_booking_count=sum(
            1 for r in bookings if r.booking_status == "confirmed"
        ),
        open_booking_request_count=open_bookings,
        last_service_name=last_service,
        next_action=action,
        next_action_text=action_text,
        do_not_contact=blocked,
        do_not_contact_channels=channels,
        lead_ids=ids(leads),
        conversation_ids=ids(conversations),
        booking_request_ids=ids(bookings),
    )


def _sort_key(customer: RetentionCustomer, segment: Optional[str]) -> tuple:
    if segment == "inactive":
        # Longest quiet first — they are the win-back priority.
        return (-customer.days_since_last_activity, customer.customer_key)
    if segment == "repeat":
        return (
            -customer.visit_count,
            -customer.booking_request_count,
            -customer.last_activity_at.timestamp(),
            customer.customer_key,
        )
    return (-customer.last_activity_at.timestamp(), customer.customer_key)


def retention_customers(
    leads: Sequence[LeadLike],
    conversations: Sequence[ConversationLike],
    booking_requests: Sequence[BookingRequestLike],
    *,
    now: Optional[datetime] = None,
    segment: Optional[str] = None,
    limit: int = 100,
    do_not_contact: Optional[Mapping[str, Iterable[str]]] = None,
) -> RetentionResult:
    """Fold the three sources into the retention list for one project.

    ``segment`` is one of :data:`SEGMENTS` or ``None`` for everyone.
    ``counts`` always covers every identified customer, so a caller can
    show segment tabs without a second request. ``do_not_contact`` maps a
    stored normalised email/phone to its blocked channel scopes.
    """
    if segment is not None and segment not in SEGMENTS:
        raise ValueError(
            f"Invalid segment {segment!r}. Allowed: {', '.join(SEGMENTS)}."
        )
    moment = _aware(now or datetime.now(timezone.utc))
    records = _records(leads, conversations, booking_requests, now=moment)
    customers = [
        _customer(group, now=moment, do_not_contact=do_not_contact or {})
        for group in _group(records)
    ]
    counts = {"all": len(customers)}
    for name in SEGMENTS:
        counts[name] = sum(1 for customer in customers if name in customer.segments)
    matching = [
        customer
        for customer in customers
        if segment is None or segment in customer.segments
    ]
    matching.sort(key=lambda customer: _sort_key(customer, segment))
    return RetentionResult(
        customers=matching[: max(0, limit)],
        total=len(matching),
        counts=counts,
    )
