"""Conversation share-link lifetime.

A share link is an unauthenticated, read-only transcript view, so it must
not live forever: every link expires a fixed number of days after it is
created. The expiry instant is stored on the conversation row
(``share_expires_at``) when sharing is enabled and enforced on the public
read; re-enabling sharing mints a fresh token with a fresh expiry.

Rows shared before expiry existed have no stored expiry. For those, the
expiry is derived from ``shared_at`` plus the configured lifetime, so an
old link gets the same total lifetime a new one would — it is neither
kept alive indefinitely nor cut off the moment this code deploys, unless
it is already older than the lifetime. A shared row with neither an
expiry nor a ``shared_at`` cannot prove its age and fails closed.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

#: Default share-link lifetime in days. Override per deployment with
#: CONVERSATION_SHARE_TTL_DAYS. Invalid values fall back to the default,
#: so a typo can never make links permanent.
DEFAULT_CONVERSATION_SHARE_TTL_DAYS = 30


def conversation_share_ttl() -> timedelta:
    """Effective lifetime of one conversation share link."""
    raw = os.environ.get("CONVERSATION_SHARE_TTL_DAYS", "")
    try:
        days = (
            int(raw) if str(raw).strip() != "" else DEFAULT_CONVERSATION_SHARE_TTL_DAYS
        )
    except (TypeError, ValueError):
        days = DEFAULT_CONVERSATION_SHARE_TTL_DAYS
    return timedelta(days=max(1, min(days, 365)))


def share_expires_at(shared_at: datetime) -> datetime:
    """Expiry instant for a link created at ``shared_at``."""
    return _as_utc(shared_at) + conversation_share_ttl()


def effective_share_expiry(conversation) -> Optional[datetime]:
    """When this conversation's share link stops working, or None.

    The stored expiry wins. Rows shared before the column existed derive
    it from ``shared_at``; a row with neither returns None, which callers
    must treat as expired (age unprovable, fail closed).
    """
    stored = getattr(conversation, "share_expires_at", None)
    if isinstance(stored, datetime):
        return _as_utc(stored)
    shared_at = getattr(conversation, "shared_at", None)
    if isinstance(shared_at, datetime):
        return share_expires_at(shared_at)
    return None


def share_link_expired(conversation, now: Optional[datetime] = None) -> bool:
    """True when the share link must no longer be honoured."""
    expires_at = effective_share_expiry(conversation)
    if expires_at is None:
        return True
    moment = _as_utc(now) if isinstance(now, datetime) else datetime.now(timezone.utc)
    return moment >= expires_at


def _as_utc(value: datetime) -> datetime:
    """Treat naive stored timestamps as UTC (the column is timestamptz)."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
