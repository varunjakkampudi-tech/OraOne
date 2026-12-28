"""Security-event triage: acknowledge / resolve workflow columns.

Revision ID: 0093_security_event_triage
Revises: 0092_worker_heartbeats

Adds the operator triage state to ``security_events``: ``status``
(open → acknowledged → resolved, existing rows start ``open`` because
they were never triaged), who acknowledged/resolved and when, and an
optional resolution note. Only platform administrators move an event,
through the audit-logged Super Admin endpoints.

Row-level security is unchanged: ``security_events`` keeps the
nullable-organization strict predicate from RLS stage 2 (``0079``) —
visible/writable to its organization session or the explicit
``app.bypass_rls = 'on'`` service context the platform-admin
dependency stamps after verifying the platform role, with ``ENABLE``
+ ``FORCE`` from ``0081``. Adding columns does not widen that
posture; no policy, grant or table is created or altered here.

Downgrade drops the triage columns, so acknowledgement/resolution
history is lost and every event returns to untriaged. Export the
columns first if the table holds live triage state.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0093_security_event_triage"
down_revision: Union[str, None] = "0092_worker_heartbeats"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "security_events",
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="open",
        ),
    )
    op.add_column(
        "security_events",
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "security_events",
        sa.Column(
            "acknowledged_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "security_events",
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "security_events",
        sa.Column(
            "resolved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "security_events",
        sa.Column("resolution_note", sa.Text(), nullable=True),
    )
    op.create_check_constraint(
        "ck_security_events_status",
        "security_events",
        "status IN ('open', 'acknowledged', 'resolved')",
    )
    op.create_index(
        "ix_security_events_status",
        "security_events",
        ["status"],
    )


def downgrade() -> None:
    op.drop_index("ix_security_events_status", table_name="security_events")
    op.drop_constraint("ck_security_events_status", "security_events", type_="check")
    op.drop_column("security_events", "resolution_note")
    op.drop_column("security_events", "resolved_by_user_id")
    op.drop_column("security_events", "resolved_at")
    op.drop_column("security_events", "acknowledged_by_user_id")
    op.drop_column("security_events", "acknowledged_at")
    op.drop_column("security_events", "status")
