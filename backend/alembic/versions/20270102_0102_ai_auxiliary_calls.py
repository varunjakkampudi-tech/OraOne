"""Recorded auxiliary AI call costs for the Super Admin console.

Revision ID: 0102_ai_auxiliary_calls
Revises: 0101_retention_prune_runs

Creates ``ai_auxiliary_calls``: one row per settled model call that
produced no reply message (titles, follow-up suggestions, scope
classification, embeddings, workflow AI steps, simulations), written
by ``usage_service.settle_ai_call`` when the reservation carries a
purpose. Reply cost already lives on message rows; this table makes
the rest of the metered spend attributable by purpose on the AI
Models page instead of leaving stored reply cost as a floor. Counts
and catalogue cost only — no prompt or reply content. Calls settled
before this migration were counted in the usage counters only and
are not backfilled, so earlier windows stay a floor and the console
says so.

The table is tenant-scoped (``organization_id``), so it gets the same
fail-closed ``tenant_isolation`` policy as ``inbound_call_usage``
(``0089``): ``ENABLE`` + ``FORCE`` row level security, policy
``TO PUBLIC``, visible and writable only for the session-pinned
tenant (``app.org_id``) or an explicit ``app.bypass_rls = 'on'``
service context (the platform-admin console reads across
organizations under that context). ``oraone_app`` receives DML
grants explicitly.

Downgrade drops the table, so recorded auxiliary cost history is
lost. Export the rows first if the history must be kept.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0102_ai_auxiliary_calls"
down_revision: Union[str, None] = "0101_retention_prune_runs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as tenant-scoped (pinned by
# backend/tests/test_rls_stage2.py and test_rls_stage3_global.py so
# the new table cannot land without an RLS decision).
TENANT_TABLES: tuple[str, ...] = ("ai_auxiliary_calls",)

_PREDICATE = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR organization_id = public.app_current_org_id()"
)


def upgrade() -> None:
    op.create_table(
        "ai_auxiliary_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column("prompt_tokens", sa.Integer()),
        sa.Column("completion_tokens", sa.Integer()),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "cost_micro_usd", sa.BigInteger(), nullable=False, server_default="0"
        ),
        sa.Column(
            "cost_status",
            sa.String(20),
            nullable=False,
            server_default="estimated",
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
            "cost_micro_usd >= 0", name="ck_ai_auxiliary_calls_cost_nonnegative"
        ),
        sa.CheckConstraint(
            "total_tokens >= 0", name="ck_ai_auxiliary_calls_tokens_nonnegative"
        ),
        sa.CheckConstraint(
            "cost_status IN ('recorded', 'estimated')",
            name="ck_ai_auxiliary_calls_cost_status",
        ),
    )
    op.create_index(
        "ix_ai_auxiliary_calls_org_created",
        "ai_auxiliary_calls",
        ["organization_id", "created_at"],
    )
    op.create_index(
        "ix_ai_auxiliary_calls_purpose_created",
        "ai_auxiliary_calls",
        ["purpose", "created_at"],
    )

    # Tenant isolation (see module docstring).
    op.execute("ALTER TABLE public.ai_auxiliary_calls ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.ai_auxiliary_calls "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.ai_auxiliary_calls FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.ai_auxiliary_calls "
        "TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and indexes with it.
    op.drop_table("ai_auxiliary_calls")
