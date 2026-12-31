"""Data-subject request queue for the Super Admin console.

Revision ID: 0099_data_subject_requests
Revises: 0098_support_ticket_workflow

Creates ``data_subject_requests``: the operator tracking record for
privacy requests (access, export, correction, deletion, consent
withdrawal) that arrive through existing channels. A platform
administrator records the request, moves it through identity
verification and in-progress, and closes it completed or rejected
with a note. Nothing here executes a request: there is no public
intake endpoint, and completing a row never exports or deletes data
by itself — the work happens through the existing account controls
and the note records what was done. ``due_at`` is an internal
30-day operating target from receipt, not a legal deadline.

The table holds requester contact details, so it gets the
service-only shape from RLS stage 3 (``0080``) with the ``ENABLE`` +
``FORCE`` hardening and explicit ``oraone_app`` grant of ``0090``:
visible and writable only under an explicit
``app.bypass_rls = 'on'`` service context (the platform-admin
dependency stamps it after verifying the platform role). Tenant and
unstamped sessions see and write nothing.

Downgrade drops the table, so recorded request history is lost.
Export the rows first if the table holds live request state.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0099_data_subject_requests"
down_revision: Union[str, None] = "0098_support_ticket_workflow"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as global/platform (pinned by
# backend/tests/test_rls_stage2.py and test_rls_stage3_global.py so
# the new table cannot land without an RLS decision).
GLOBAL_TABLES: tuple[str, ...] = ("data_subject_requests",)
SERVICE_ONLY_TABLES: tuple[str, ...] = ("data_subject_requests",)

_PREDICATE = "current_setting('app.bypass_rls', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "data_subject_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("request_type", sa.String(24), nullable=False),
        sa.Column(
            "status",
            sa.String(24),
            nullable=False,
            server_default="received",
        ),
        sa.Column(
            "source",
            sa.String(24),
            nullable=False,
            server_default="email",
        ),
        sa.Column("requester_email", sa.String(255), nullable=False),
        sa.Column("requester_name", sa.String(160), nullable=True),
        sa.Column(
            "subject_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "assigned_to_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("identity_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "identity_verified_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status_changed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("completion_note", sa.Text(), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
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
        sa.CheckConstraint(
            "request_type IN ('access', 'export', 'correction', 'deletion', "
            "'withdraw_consent', 'other')",
            name="ck_data_subject_requests_request_type",
        ),
        sa.CheckConstraint(
            "status IN ('received', 'identity_verification', 'in_progress', "
            "'completed', 'rejected')",
            name="ck_data_subject_requests_status",
        ),
        sa.CheckConstraint(
            "source IN ('email', 'contact_form', 'account_settings', 'other')",
            name="ck_data_subject_requests_source",
        ),
    )
    op.create_index(
        "ix_data_subject_requests_status",
        "data_subject_requests",
        ["status"],
    )
    op.create_index(
        "ix_data_subject_requests_due_at",
        "data_subject_requests",
        ["due_at"],
    )
    op.create_index(
        "ix_data_subject_requests_assigned_to",
        "data_subject_requests",
        ["assigned_to_user_id"],
    )

    # Service-only isolation (see module docstring).
    op.execute("ALTER TABLE public.data_subject_requests ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.data_subject_requests "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.data_subject_requests FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.data_subject_requests "
        "TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and indexes with it.
    op.drop_table("data_subject_requests")
