"""Recorded retention prune passes for the Super Admin console.

Revision ID: 0101_retention_prune_runs
Revises: 0100_support_ticket_replies

Creates ``retention_prune_runs``: one row per successful daily
retention prune pass, inserted by ``prune_retention`` in the same
transaction as the deletes it counts (started/finished times, total
removed, removed counts per target key — counts only, never record
content or identities). A failed pass rolls its deletes back and
records nothing, so the console reports the latest recorded pass and
an ageing latest run is the honest signal that passes are failing or
the worker is down. Passes that ran before this migration were
written to the worker log only and are not backfilled; until the
first recorded pass the console states that none is recorded yet.
Run history older than 400 days is deleted by the pass itself.

The table holds platform operational counts, so it gets the
service-only shape from RLS stage 3 (``0080``) with the ``ENABLE``
+ ``FORCE`` hardening and explicit ``oraone_app`` grant of ``0090``:
visible and writable only under an explicit
``app.bypass_rls = 'on'`` service context (the worker's prune session
and the platform-admin dependency both stamp it). Tenant and
unstamped sessions see and write nothing.

Downgrade drops the table, so recorded pass history is lost. Export
the rows first if the history must be kept.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0101_retention_prune_runs"
down_revision: Union[str, None] = "0100_support_ticket_replies"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as global/platform (pinned by
# backend/tests/test_rls_stage2.py and test_rls_stage3_global.py so
# the new table cannot land without an RLS decision).
GLOBAL_TABLES: tuple[str, ...] = ("retention_prune_runs",)
SERVICE_ONLY_TABLES: tuple[str, ...] = ("retention_prune_runs",)

_PREDICATE = "current_setting('app.bypass_rls', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "retention_prune_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "total_removed",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "removed_counts",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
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
            "total_removed >= 0",
            name="ck_retention_prune_runs_total_removed",
        ),
        sa.CheckConstraint(
            "finished_at >= started_at",
            name="ck_retention_prune_runs_window",
        ),
    )
    op.create_index(
        "ix_retention_prune_runs_finished",
        "retention_prune_runs",
        ["finished_at"],
    )

    # Service-only isolation (see module docstring).
    op.execute("ALTER TABLE public.retention_prune_runs ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.retention_prune_runs "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.retention_prune_runs FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.retention_prune_runs "
        "TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and index with it.
    op.drop_table("retention_prune_runs")
