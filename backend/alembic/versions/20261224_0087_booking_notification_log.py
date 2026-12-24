"""Booking-request owner-notification bookkeeping.

Revision ID: 0087_booking_notification_log
Revises: 0086_newsletter_cooldown

``booking_requests`` gains ``notification_log`` (JSONB, default ``{}``):
which owner/admin addresses were already emailed for the ``created``
event and for each status transition, mirroring how lead alerts record
``owner_notified_addresses``. The notification helper
(``app/services/notifications.py``) skips recorded addresses, so a repeat
submission, a same-status retry, or a re-run of the background task never
sends a second copy. The column is internal only; no API schema exposes
it.

Existing rows start with an empty log and are not backfilled: creation
alerts fire only for requests created after this lands, so nobody is
emailed about old requests. A later status change on an older row still
notifies once for that transition.

Downgrade drops the column, so the record of who was emailed is lost; a
re-upgrade could then re-email addresses for a repeated event.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0087_booking_notification_log"
down_revision: Union[str, None] = "0086_newsletter_cooldown"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "booking_requests",
        sa.Column(
            "notification_log",
            postgresql.JSONB(),
            nullable=False,
            server_default="{}",
        ),
    )


def downgrade() -> None:
    op.drop_column("booking_requests", "notification_log")
