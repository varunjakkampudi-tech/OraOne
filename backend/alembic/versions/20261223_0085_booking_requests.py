"""Booking requests: visitors ask, the team confirms.

Revision ID: 0085_booking_requests
Revises: 0084_widget_dedupe_constraints

Creates ``booking_requests``. A visitor on a published widget can request
a booking (service, preferred date/time as an instant and/or their own
words, and contact details); the row is stored ``requested`` and only the
team can move it to ``confirmed`` / ``declined`` / ``cancelled``. Capture
never confirms a booking.

Dedupe is enforced by the database: ``dedupe_key`` hashes organization +
project + contact + service + preferred time, with one live
(``requested``/``confirmed``) row per key, and one row per client
``idempotency_key`` within a visitor session. Declined/cancelled history
does not block a fresh request for the same slot.

The table is tenant-scoped like ``escalations``/``leads``, so it gets the
same fail-closed ``tenant_isolation`` policy the RLS stages (0078-0081)
installed elsewhere: ``ENABLE`` + ``FORCE`` row level security, policy
``TO PUBLIC``, visible/writable only for the session-pinned tenant
(``app.org_id``) or an explicit ``app.bypass_rls = 'on'`` service
context. ``oraone_app`` receives DML grants explicitly (the stage-1
default privileges would also cover it when the creating role matches).

Downgrade drops the table, so any booking requests are lost. Export them
first if the table holds live requests.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0085_booking_requests"
down_revision: Union[str, None] = "0084_widget_dedupe_constraints"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as tenant-scoped (pinned by
# backend/tests/test_rls_stage2.py so the new table cannot land without
# an RLS decision).
TENANT_TABLES: tuple[str, ...] = ("booking_requests",)

_PREDICATE = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR organization_id = public.app_current_org_id()"
)


def upgrade() -> None:
    op.create_table(
        "booking_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "widget_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("widgets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "widget_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("widget_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("leads.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("service_name", sa.String(200), nullable=False),
        sa.Column("preferred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("preferred_text", sa.String(200), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("contact_name", sa.String(160), nullable=True),
        sa.Column("contact_email", sa.String(255), nullable=True),
        sa.Column("contact_phone", sa.String(40), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="requested",
        ),
        sa.Column("owner_note", sa.Text(), nullable=True),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status_changed_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source",
            sa.String(40),
            nullable=False,
            server_default="widget",
        ),
        sa.Column("idempotency_key", sa.String(80), nullable=True),
        sa.Column("dedupe_key", sa.String(64), nullable=False),
        sa.CheckConstraint(
            "status IN ('requested', 'confirmed', 'declined', 'cancelled')",
            name="ck_booking_requests_status",
        ),
        sa.CheckConstraint(
            "preferred_at IS NOT NULL OR preferred_text IS NOT NULL",
            name="ck_booking_requests_preferred",
        ),
        sa.CheckConstraint(
            "contact_email IS NOT NULL OR contact_phone IS NOT NULL",
            name="ck_booking_requests_contact",
        ),
    )
    op.create_index(
        "ix_booking_requests_org_project_status",
        "booking_requests",
        ["organization_id", "project_id", "status"],
    )
    op.create_index(
        "ix_booking_requests_org_project_created",
        "booking_requests",
        ["organization_id", "project_id", "created_at"],
    )
    op.create_index("ix_booking_requests_lead_id", "booking_requests", ["lead_id"])
    op.create_index(
        "ix_booking_requests_widget_session_id",
        "booking_requests",
        ["widget_session_id"],
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_booking_requests_live_dedupe
        ON booking_requests (dedupe_key)
        WHERE status IN ('requested', 'confirmed')
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_booking_requests_session_idempotency
        ON booking_requests (widget_session_id, idempotency_key)
        WHERE widget_session_id IS NOT NULL AND idempotency_key IS NOT NULL
        """
    )

    # Tenant isolation, matching stages 0078-0081 (see module docstring).
    op.execute("ALTER TABLE public.booking_requests ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.booking_requests "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.booking_requests FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.booking_requests TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and indexes with it.
    op.drop_table("booking_requests")
