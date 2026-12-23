"""Newsletter confirmation-email resend cooldown.

Revision ID: 0086_newsletter_confirmation_cooldown
Revises: 0084_widget_dedupe_constraints

Repeat subscribe requests for a pending address each rotated the
confirmation token and emailed the address again, so anyone could bomb
an inbox (and burn mail-provider quota) by re-submitting the form, and
each repeat invalidated the confirmation link already delivered.

``newsletter_subscribers`` gains ``confirmation_email_sent_at``: the
per-address cooldown claim for the current pending cycle. Starting a
cycle stamps it in the same commit as the tokens; while it is inside
the cooldown window (one hour, ``app/services/newsletter.py``) a repeat
subscribe sends nothing and rotates nothing. A provider refusal clears
the stamp, so a retry after a failed send is never held back.

Pending rows that already hold a live confirmation link are backfilled
from ``confirm_token_expires_at`` minus the 48-hour link lifetime the
service issues, which is when their cycle started, so deploying this
does not open a fresh window to re-email them or rotate their links.
A pre-migration cycle whose email was in fact refused may therefore be
held back for the remainder of that one-hour window; after it, a fresh
subscribe resends as before.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0086_newsletter_confirmation_cooldown"
down_revision: Union[str, None] = "0085_booking_requests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "newsletter_subscribers",
        sa.Column(
            "confirmation_email_sent_at", sa.DateTime(timezone=True), nullable=True
        ),
    )
    op.execute(
        """
        UPDATE newsletter_subscribers
        SET confirmation_email_sent_at =
            confirm_token_expires_at - interval '48 hours'
        WHERE status = 'pending'
          AND confirm_token_hash IS NOT NULL
          AND confirm_token_expires_at IS NOT NULL
          AND confirmation_email_sent_at IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("newsletter_subscribers", "confirmation_email_sent_at")
