"""Operational alerts: durable alert records for the admin console.

Revision ID: 0094_operational_alerts
Revises: 0093_security_event_triage

Creates ``operational_alerts``: one row per alert condition, keyed by
the stable ``alert_key``. Evaluators in
``app.services.operational_alerts`` upsert the row while a condition
holds (error-rate breach first; worker-stale and
security-unacknowledged conditions share the same table), resolve it
when the condition clears on sufficient data, and reopen it on
recurrence, so the Super Admin console shows firing/resolved state
with the measurements behind each decision. A row is a record, not a
notification: operator webhook/paging delivery is not built here and
nothing in this migration implies an operator was paged.

The table is platform/global operator data, not tenant-scoped, so it
gets the service-only shape from RLS stage 3 (``0080``) with the
``ENABLE`` + ``FORCE`` hardening and explicit ``oraone_app`` grant of
``0090``: visible and writable only under an explicit
``app.bypass_rls = 'on'`` service context (evaluators, platform-admin
reads). Tenant and unstamped sessions see and write nothing. No
tenant data or credential is stored.

Downgrade drops the table, so recorded alert state and history are
lost and evaluators recreate rows on their next run. Export the rows
first if the table holds live alert history.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0094_operational_alerts"
down_revision: Union[str, None] = "0093_security_event_triage"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as global/platform (pinned by
# backend/tests/test_rls_stage2.py and test_rls_stage3_global.py so the
# new table cannot land without an RLS decision).
GLOBAL_TABLES: tuple[str, ...] = ("operational_alerts",)
SERVICE_ONLY_TABLES: tuple[str, ...] = ("operational_alerts",)

_PREDICATE = "current_setting('app.bypass_rls', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "operational_alerts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        # Stable identity of the condition, e.g. "error_rate_breach";
        # the upsert key.
        sa.Column("alert_key", sa.String(128), nullable=False),
        sa.Column("kind", sa.String(48), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column(
            "status",
            sa.String(16),
            nullable=False,
            server_default="firing",
        ),
        sa.Column("summary", sa.Text(), nullable=False),
        # Measurements behind the decision; no tenant data.
        sa.Column("details", postgresql.JSONB(), nullable=True),
        sa.Column("first_fired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "occurrence_count",
            sa.BigInteger(),
            nullable=False,
            server_default="1",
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
        sa.UniqueConstraint(
            "alert_key",
            name="uq_operational_alerts_alert_key",
        ),
        sa.CheckConstraint(
            "status IN ('firing', 'resolved')",
            name="ck_operational_alerts_status",
        ),
        sa.CheckConstraint(
            "occurrence_count >= 1",
            name="ck_operational_alerts_occurrence_count",
        ),
    )
    op.create_index(
        "ix_operational_alerts_status",
        "operational_alerts",
        ["status"],
    )
    op.create_index(
        "ix_operational_alerts_kind",
        "operational_alerts",
        ["kind"],
    )
    op.create_index(
        "ix_operational_alerts_last_evaluated",
        "operational_alerts",
        ["last_evaluated_at"],
    )

    # Service-only isolation (see module docstring).
    op.execute("ALTER TABLE public.operational_alerts ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.operational_alerts "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.operational_alerts FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.operational_alerts "
        "TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and indexes with it.
    op.drop_table("operational_alerts")
