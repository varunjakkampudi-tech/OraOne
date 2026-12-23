"""Newsletter double opt-in state.

Revision ID: 0082_newsletter_double_opt_in
Revises: 0081_rls_force

``newsletter_subscribers`` gains an explicit subscription state so an
address is only treated as subscribed after it opens the emailed
confirmation link:

- ``status``: ``pending`` / ``confirmed`` / ``unsubscribed``;
- ``confirmed_at`` / ``unsubscribed_at`` timestamps;
- ``confirm_token_hash`` + ``confirm_token_expires_at``: SHA-256 hash of
  the single-use, expiring confirmation token (raw token only ever
  exists in the emailed link);
- ``unsubscribe_token_hash``: SHA-256 hash of the per-cycle unsubscribe
  token.

Rows collected before this migration were never confirmed, so they start
as ``pending`` with no token issued; subscribing again issues a
confirmation link. They must not be treated as subscribed until then.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0082_newsletter_double_opt_in"
down_revision: Union[str, None] = "0081_rls_force"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "newsletter_subscribers",
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "newsletter_subscribers",
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "newsletter_subscribers",
        sa.Column("unsubscribed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "newsletter_subscribers",
        sa.Column("confirm_token_hash", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "newsletter_subscribers",
        sa.Column(
            "confirm_token_expires_at", sa.DateTime(timezone=True), nullable=True
        ),
    )
    op.add_column(
        "newsletter_subscribers",
        sa.Column("unsubscribe_token_hash", sa.String(length=64), nullable=True),
    )
    op.create_check_constraint(
        "ck_newsletter_subscribers_status",
        "newsletter_subscribers",
        "status IN ('pending', 'confirmed', 'unsubscribed')",
    )
    op.create_index(
        "ix_newsletter_subscribers_confirm_token_hash",
        "newsletter_subscribers",
        ["confirm_token_hash"],
    )
    op.create_index(
        "ix_newsletter_subscribers_unsubscribe_token_hash",
        "newsletter_subscribers",
        ["unsubscribe_token_hash"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_newsletter_subscribers_unsubscribe_token_hash",
        table_name="newsletter_subscribers",
    )
    op.drop_index(
        "ix_newsletter_subscribers_confirm_token_hash",
        table_name="newsletter_subscribers",
    )
    op.drop_constraint(
        "ck_newsletter_subscribers_status",
        "newsletter_subscribers",
        type_="check",
    )
    op.drop_column("newsletter_subscribers", "unsubscribe_token_hash")
    op.drop_column("newsletter_subscribers", "confirm_token_expires_at")
    op.drop_column("newsletter_subscribers", "confirm_token_hash")
    op.drop_column("newsletter_subscribers", "unsubscribed_at")
    op.drop_column("newsletter_subscribers", "confirmed_at")
    op.drop_column("newsletter_subscribers", "status")
