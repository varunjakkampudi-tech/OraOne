"""Conversations: record the teammate responsible for follow-up.

Revision ID: 0077_conversation_assigned_to
Revises: 0076_signup_consents

Adds ``conversations.assigned_to`` (nullable FK to ``users.id``,
``ON DELETE SET NULL``) plus an index for assignee lookups. Existing rows
are left NULL (not assigned). Downgrade drops the index and the column.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0077_conversation_assigned_to"
down_revision: Union[str, None] = "0076_signup_consents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "assigned_to",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_conversations_assigned_to", "conversations", ["assigned_to"])


def downgrade() -> None:
    op.drop_index("ix_conversations_assigned_to", table_name="conversations")
    op.drop_column("conversations", "assigned_to")
