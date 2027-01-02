"""Teach-from-escalation link columns and taught-document uniqueness.

Revision ID: 0103_escalation_teach
Revises: 0102_ai_auxiliary_calls

Adds ``escalations.taught_document_id`` / ``taught_at`` /
``taught_by_user_id`` so the unanswered-question queue can show that
an item was already turned into a knowledge document, by whom and
when (ids and a timestamp only; the document holds the answer text).
Both foreign keys are ``ON DELETE SET NULL`` so removing the
document or the user never deletes the escalation, and a removed
document lets the item be taught again.

Also adds the partial unique index
``uq_documents_one_taught_per_escalation`` on ``documents``: at most
one live taught document (``source = 'escalation'``,
``external_id`` = escalation id) per escalation, so a double-tap or
two concurrent teaches cannot create duplicates. Soft-deleted taught
documents are excluded so re-teaching after a delete still works.

No RLS change: ``escalations`` and ``documents`` already carry their
tenant policies; new columns inherit them.

Downgrade drops the index and the three columns, so the taught link
history is lost (the documents themselves stay). Export the columns
first if the history must be kept.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0103_escalation_teach"
down_revision: Union[str, None] = "0102_ai_auxiliary_calls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "escalations",
        sa.Column(
            "taught_document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="SET NULL"),
        ),
    )
    op.add_column(
        "escalations",
        sa.Column("taught_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "escalations",
        sa.Column(
            "taught_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
    )
    op.create_index(
        "uq_documents_one_taught_per_escalation",
        "documents",
        ["external_id"],
        unique=True,
        postgresql_where=sa.text(
            "source = 'escalation' AND external_id IS NOT NULL AND deleted_at IS NULL"
        ),
    )


def downgrade() -> None:
    op.drop_index("uq_documents_one_taught_per_escalation", table_name="documents")
    op.drop_column("escalations", "taught_by_user_id")
    op.drop_column("escalations", "taught_at")
    op.drop_column("escalations", "taught_document_id")
