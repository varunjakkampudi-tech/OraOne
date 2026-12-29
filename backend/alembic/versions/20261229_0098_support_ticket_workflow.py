"""Support-ticket workflow: status and assignment on contact submissions.

Revision ID: 0098_support_ticket_workflow
Revises: 0097_request_bucket_latency

Adds the operator workflow state to ``contact_submissions`` (the rows
``POST /api/contact`` stores and the admin Support inbox lists):
``ticket_status`` (new → in_progress → resolved, reopening returns to
in_progress; existing rows start ``new`` because they were never
triaged), the assigned platform administrator and when they were
assigned, who last moved the status and when, and an optional
resolution note. Only platform administrators move or assign a ticket,
through the audit-logged Super Admin endpoints; assignment to a
non-administrator, suspended or deleted account is refused.

Row-level security is unchanged: ``contact_submissions`` is a
service-only table (RLS stage 3, ``0080``) with ``ENABLE`` + ``FORCE``
from ``0081`` — visible/writable only in the explicit
``app.bypass_rls = 'on'`` service context the platform-admin
dependency stamps after verifying the platform role. Adding columns
does not widen that posture; no policy, grant or table is created or
altered here.

Downgrade drops the workflow columns, so ticket status, assignment and
resolution history are lost and every submission returns to untriaged.
Export the columns first if the table holds live ticket state.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0098_support_ticket_workflow"
down_revision: Union[str, None] = "0097_request_bucket_latency"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "contact_submissions",
        sa.Column(
            "ticket_status",
            sa.String(20),
            nullable=False,
            server_default="new",
        ),
    )
    op.add_column(
        "contact_submissions",
        sa.Column(
            "assigned_to_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "contact_submissions",
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "contact_submissions",
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "contact_submissions",
        sa.Column(
            "status_changed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "contact_submissions",
        sa.Column("resolution_note", sa.Text(), nullable=True),
    )
    op.create_check_constraint(
        "ck_contact_submissions_ticket_status",
        "contact_submissions",
        "ticket_status IN ('new', 'in_progress', 'resolved')",
    )
    op.create_index(
        "ix_contact_submissions_ticket_status",
        "contact_submissions",
        ["ticket_status"],
    )
    op.create_index(
        "ix_contact_submissions_assigned_to",
        "contact_submissions",
        ["assigned_to_user_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_contact_submissions_assigned_to", table_name="contact_submissions"
    )
    op.drop_index(
        "ix_contact_submissions_ticket_status", table_name="contact_submissions"
    )
    op.drop_constraint(
        "ck_contact_submissions_ticket_status",
        "contact_submissions",
        type_="check",
    )
    op.drop_column("contact_submissions", "resolution_note")
    op.drop_column("contact_submissions", "status_changed_by_user_id")
    op.drop_column("contact_submissions", "status_changed_at")
    op.drop_column("contact_submissions", "assigned_at")
    op.drop_column("contact_submissions", "assigned_to_user_id")
    op.drop_column("contact_submissions", "ticket_status")
