"""Support-ticket reply drafts for the Super Admin console.

Revision ID: 0100_support_ticket_replies
Revises: 0099_data_subject_requests

Creates ``support_ticket_replies``: reply drafts a platform
administrator composes in the console against a contact/demo/sales
ticket. A draft is a record only — the platform sends nothing. The
only configured Resend sender is the sign-in code identity
(``RESEND_FROM``, default ``auth@oraone.in``), and sending customer
replies from it, with customer answers landing in that mailbox,
needs an owner decision on the support sender identity (and where
replies are read) before any sending slice is built. ``status``
therefore only allows ``draft``; a sending slice widens the check
constraint with its own migration. The console labels every draft
"not sent" and sending still happens from the team mailbox.

The table holds operator-written reply text, so it gets the
service-only shape from RLS stage 3 (``0080``) with the ``ENABLE``
+ ``FORCE`` hardening and explicit ``oraone_app`` grant of ``0090``:
visible and writable only under an explicit
``app.bypass_rls = 'on'`` service context (the platform-admin
dependency stamps it after verifying the platform role). Tenant and
unstamped sessions see and write nothing.

Downgrade drops the table, so recorded drafts are lost. Export the
rows first if the table holds live draft state.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0100_support_ticket_replies"
down_revision: Union[str, None] = "0099_data_subject_requests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as global/platform (pinned by
# backend/tests/test_rls_stage2.py and test_rls_stage3_global.py so
# the new table cannot land without an RLS decision).
GLOBAL_TABLES: tuple[str, ...] = ("support_ticket_replies",)
SERVICE_ONLY_TABLES: tuple[str, ...] = ("support_ticket_replies",)

_PREDICATE = "current_setting('app.bypass_rls', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "support_ticket_replies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "ticket_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contact_submissions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="draft",
        ),
        sa.Column(
            "author_user_id",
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
            "status IN ('draft')",
            name="ck_support_ticket_replies_status",
        ),
    )
    op.create_index(
        "ix_support_ticket_replies_ticket",
        "support_ticket_replies",
        ["ticket_id"],
    )
    op.create_index(
        "ix_support_ticket_replies_ticket_created",
        "support_ticket_replies",
        ["ticket_id", "created_at"],
    )

    # Service-only isolation (see module docstring).
    op.execute("ALTER TABLE public.support_ticket_replies ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.support_ticket_replies "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.support_ticket_replies FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.support_ticket_replies "
        "TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and indexes with it.
    op.drop_table("support_ticket_replies")
