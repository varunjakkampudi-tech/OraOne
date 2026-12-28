"""Worker heartbeats: background-worker liveness for the admin console.

Revision ID: 0092_worker_heartbeats
Revises: 0091_request_hourly_buckets

Creates ``worker_heartbeats``. The dedicated background worker process
(``backend/worker.py``: workflow scheduler, webhook outbox, escalations,
retention pruning, daily reports, stuck-job sweep) upserts one row per
process identity (worker name + hostname + pid) every 30 seconds with
its start time and application version. The Super Admin console reads
the rows and reports each worker as alive (seen within 90 seconds),
stale (seen before, not recently) or never seen (no row) — it never
reports the worker operational on faith.

The table is platform/global operator data, not tenant-scoped, so it
gets the service-only shape from RLS stage 3 (``0080``) with the
``ENABLE`` + ``FORCE`` hardening and explicit ``oraone_app`` grant of
``0090``: visible and writable only under an explicit
``app.bypass_rls = 'on'`` service context (the worker's heartbeat
writes, platform-admin reads). Tenant and unstamped sessions see and
write nothing. No tenant data, credential or host path is stored; the
hostname is the container/host name the worker itself reports.

Downgrade drops the table, so heartbeat history is lost and the
console returns to reporting the worker as unknown.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0092_worker_heartbeats"
down_revision: Union[str, None] = "0091_request_hourly_buckets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as global/platform (pinned by
# backend/tests/test_rls_stage2.py and test_rls_stage3_global.py so the
# new table cannot land without an RLS decision).
GLOBAL_TABLES: tuple[str, ...] = ("worker_heartbeats",)
SERVICE_ONLY_TABLES: tuple[str, ...] = ("worker_heartbeats",)

_PREDICATE = "current_setting('app.bypass_rls', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "worker_heartbeats",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("worker_name", sa.String(80), nullable=False),
        sa.Column("hostname", sa.String(255), nullable=False),
        sa.Column("pid", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "heartbeat_count",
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
        sa.CheckConstraint(
            "pid > 0",
            name="ck_worker_heartbeats_pid",
        ),
        sa.CheckConstraint(
            "heartbeat_count >= 1",
            name="ck_worker_heartbeats_count",
        ),
        sa.UniqueConstraint(
            "worker_name",
            "hostname",
            "pid",
            name="uq_worker_heartbeats_identity",
        ),
    )
    op.create_index(
        "ix_worker_heartbeats_last_seen",
        "worker_heartbeats",
        ["last_seen_at"],
    )
    op.create_index(
        "ix_worker_heartbeats_name_seen",
        "worker_heartbeats",
        ["worker_name", "last_seen_at"],
    )

    # Service-only isolation (see module docstring).
    op.execute("ALTER TABLE public.worker_heartbeats ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.worker_heartbeats "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.worker_heartbeats FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.worker_heartbeats TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and indexes with it.
    op.drop_table("worker_heartbeats")
