"""Schemas for the customer retention list.

The list is derived from records the business already has (leads,
conversations, booking requests). Counts are counts of those records;
nothing here is estimated, and no message is ever sent from this surface.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class RetentionCustomerRead(BaseModel):
    """One identified customer and the plain-language next step."""

    customer_key: str
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    # Any of inactive | repeat | recent; a customer can be in several.
    segments: list[str]
    first_seen_at: datetime
    last_activity_at: datetime
    days_since_last_activity: int
    # Visits de-duplicate a lead/booking captured inside a conversation;
    # the per-source counts below are the raw record counts.
    visit_count: int
    lead_count: int
    conversation_count: int
    booking_request_count: int
    confirmed_booking_count: int
    open_booking_request_count: int
    last_service_name: Optional[str] = None
    next_action: str
    next_action_text: str
    do_not_contact: bool
    do_not_contact_channels: list[str]
    lead_ids: list[uuid.UUID]
    conversation_ids: list[uuid.UUID]
    booking_request_ids: list[uuid.UUID]


class RetentionCounts(BaseModel):
    """Customers per segment, counted before filtering or limiting."""

    all: int
    inactive: int
    repeat: int
    recent: int


class RetentionCustomersRead(BaseModel):
    segment: Optional[str] = None
    # Customers matching the segment, before ``limit``.
    total: int
    counts: RetentionCounts
    # True when a source hit its read cap, so older customers may be
    # missing from the list and the counts.
    truncated: bool
    customers: list[RetentionCustomerRead]
