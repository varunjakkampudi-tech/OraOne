"""Conversation share links expire.

Revision ID: 0083_conversation_share_expiry
Revises: 0082_newsletter_double_opt_in

``conversations`` gains ``share_expires_at``: the instant a public share
link stops working. Sharing sets it to ``shared_at`` plus the configured
lifetime (``CONVERSATION_SHARE_TTL_DAYS``, default 30 days, clamped to
1-365) and the public read refuses expired links with 410.

Links shared before this migration had no expiry. They are backfilled
with the default lifetime measured from when they were shared
(``shared_at + 30 days``), so an old link gets the same total lifetime a
new one would: it is neither kept alive indefinitely nor cut off at
deploy time unless it is already older than the lifetime. The read path
also derives the same expiry for any shared row that still has no stored
value, and fails closed when a row has neither expiry nor ``shared_at``.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0083_conversation_share_expiry"
down_revision: Union[str, None] = "0082_newsletter_double_opt_in"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("share_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        """
        UPDATE conversations
        SET share_expires_at = shared_at + interval '30 days'
        WHERE share_token IS NOT NULL
          AND shared_at IS NOT NULL
          AND share_expires_at IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("conversations", "share_expires_at")
