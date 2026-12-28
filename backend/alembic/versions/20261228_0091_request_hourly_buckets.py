"""Hourly request buckets: persisted platform-wide error-rate denominator.

Revision ID: 0091_request_hourly_buckets
Revises: 0090_backup_status_records

Creates ``request_hourly_buckets``: one row per UTC hour holding the
total HTTP requests and server (5xx) errors observed by every worker.
Workers accumulate counts in-process and flush them in batches with an
atomic upsert (``app.services.request_buckets``), so the Super Admin
error rate against the below-0.5% target is platform-wide and survives
restarts instead of being one worker's counters since it started. No
path, actor or tenant data is stored — counts only.

The table is platform/global operator data, not tenant-scoped, so it
gets the service-only shape from RLS stage 3 (``0080``) with the
``ENABLE`` + ``FORCE`` hardening and explicit ``oraone_app`` grant of
``0090``: visible and writable only under an explicit
``app.bypass_rls = 'on'`` service context (worker flushes, platform
admin reads). Tenant and unstamped sessions see and write nothing.

Downgrade drops the table, so persisted request history is lost and
the console returns to per-worker counters. Export the rows first if
the table holds live history.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0091_request_hourly_buckets"
down_revision: Union[str, None] = "0090_backup_status_records"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as global/platform (pinned by
# backend/tests/test_rls_stage2.py and test_rls_stage3_global.py so the
# new table cannot land without an RLS decision).
GLOBAL_TABLES: tuple[str, ...] = ("request_hourly_buckets",)
SERVICE_ONLY_TABLES: tuple[str, ...] = ("request_hourly_buckets",)

_PREDICATE = "current_setting('app.bypass_rls', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "request_hourly_buckets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        # Start of the UTC hour the counts belong to; the upsert key.
        sa.Column("bucket_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "total_requests",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "server_errors",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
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
            "bucket_start",
            name="uq_request_hourly_buckets_bucket_start",
        ),
        sa.CheckConstraint(
            "total_requests >= 0",
            name="ck_request_hourly_buckets_total_requests",
        ),
        sa.CheckConstraint(
            "server_errors >= 0 AND server_errors <= total_requests",
            name="ck_request_hourly_buckets_server_errors",
        ),
    )
    op.create_index(
        "ix_request_hourly_buckets_bucket_start",
        "request_hourly_buckets",
        ["bucket_start"],
    )

    # Service-only isolation (see module docstring).
    op.execute("ALTER TABLE public.request_hourly_buckets ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.request_hourly_buckets "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.request_hourly_buckets FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.request_hourly_buckets "
        "TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and index with it.
    op.drop_table("request_hourly_buckets")
