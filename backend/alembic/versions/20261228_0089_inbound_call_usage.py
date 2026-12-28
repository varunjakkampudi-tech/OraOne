"""Inbound call usage: durable metering for answered inbound calls.

Revision ID: 0089_inbound_call_usage
Revises: 0088_chunks_org_not_null

Creates ``inbound_call_usage``. One row is written when an inbound voice
call is admitted, reserving the maximum call length against the
organization's minute and spend caps (see
``app.services.calls.guardrails.admit_inbound_call``). The provider call id
is unique, so a retried webhook cannot meter the same call twice. No caller
number is stored.

The table is tenant-scoped, so it gets the same fail-closed
``tenant_isolation`` policy the RLS stages (0078-0081) installed elsewhere:
``ENABLE`` + ``FORCE`` row level security, policy ``TO PUBLIC``, visible and
writable only for the session-pinned tenant (``app.org_id``) or an explicit
``app.bypass_rls = 'on'`` service context. ``oraone_app`` receives DML
grants explicitly (the stage-1 default privileges would also cover it when
the creating role matches).

Downgrade drops the table, so inbound metering history is lost and inbound
calls stop being counted against the caps. Export the rows first if the
table holds live usage.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0089_inbound_call_usage"
down_revision: Union[str, None] = "0088_chunks_org_not_null"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as tenant-scoped (pinned by
# backend/tests/test_rls_stage2.py so the new table cannot land without
# an RLS decision).
TENANT_TABLES: tuple[str, ...] = ("inbound_call_usage",)

_PREDICATE = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR organization_id = public.app_current_org_id()"
)


def upgrade() -> None:
    op.create_table(
        "inbound_call_usage",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("twilio_call_sid", sa.String(64), nullable=False),
        sa.Column("reserved_minutes", sa.Integer(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "reserved_minutes > 0",
            name="ck_inbound_call_usage_reserved_minutes",
        ),
    )
    op.create_index(
        "ix_inbound_call_usage_organization_id",
        "inbound_call_usage",
        ["organization_id"],
    )
    op.create_index(
        "ix_inbound_call_usage_org_started",
        "inbound_call_usage",
        ["organization_id", "started_at"],
    )
    op.create_index(
        "ix_inbound_call_usage_twilio_call_sid",
        "inbound_call_usage",
        ["twilio_call_sid"],
        unique=True,
    )

    # Tenant isolation, matching stages 0078-0081 (see module docstring).
    op.execute("ALTER TABLE public.inbound_call_usage ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.inbound_call_usage "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.inbound_call_usage FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.inbound_call_usage "
        "TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and indexes with it.
    op.drop_table("inbound_call_usage")
