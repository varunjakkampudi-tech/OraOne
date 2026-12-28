"""Backup status records: host-reported backup / restore-drill outcomes.

Revision ID: 0090_backup_status_records
Revises: 0089_inbound_call_usage

Creates ``backup_status_records``. Backups run on the host, usually
outside the app container, so the Super Admin console cannot see the
backup directory (``ORAONE_BACKUP_DIR`` visibility stays as a secondary
signal). The backup and restore-drill scripts record one row per run
through the token-authenticated internal endpoint (or a platform admin
records a manual run), and the console reads the latest backup and
restore-drill rows with age and staleness warnings. No path, passphrase
location or other secret is stored; ``location_label`` is a short
operator label validated server-side to reject path-like values.

The table is platform/global operator data, not tenant-scoped, so it
gets the service-only shape from RLS stage 3 (``0080``) with the
``ENABLE`` + ``FORCE`` hardening and explicit ``oraone_app`` grant of
``0089``: visible and writable only under an explicit
``app.bypass_rls = 'on'`` service context (platform admin reads, the
authenticated recording endpoint). Tenant and unstamped sessions see
and write nothing.

Downgrade drops the table, so recorded backup/drill history is lost and
the console returns to directory-visibility-only reporting. Export the
rows first if the table holds live history.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0090_backup_status_records"
down_revision: Union[str, None] = "0089_inbound_call_usage"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables this migration classifies as global/platform (pinned by
# backend/tests/test_rls_stage2.py and test_rls_stage3_global.py so the
# new table cannot land without an RLS decision).
GLOBAL_TABLES: tuple[str, ...] = ("backup_status_records",)
SERVICE_ONLY_TABLES: tuple[str, ...] = ("backup_status_records",)

_PREDICATE = "current_setting('app.bypass_rls', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "backup_status_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("mode", sa.String(20), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("location_label", sa.String(120), nullable=True),
        sa.Column("alembic_revision", sa.String(128), nullable=True),
        sa.Column("error_code", sa.String(60), nullable=True),
        sa.Column(
            "source",
            sa.String(20),
            nullable=False,
            server_default="host",
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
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
            "kind IN ('backup', 'restore_drill')",
            name="ck_backup_status_records_kind",
        ),
        sa.CheckConstraint(
            "status IN ('succeeded', 'failed')",
            name="ck_backup_status_records_status",
        ),
        sa.CheckConstraint(
            "size_bytes IS NULL OR size_bytes >= 0",
            name="ck_backup_status_records_size_bytes",
        ),
        sa.UniqueConstraint(
            "idempotency_key",
            name="uq_backup_status_records_idempotency_key",
        ),
    )
    op.create_index(
        "ix_backup_status_records_kind_occurred",
        "backup_status_records",
        ["kind", "occurred_at"],
    )
    op.create_index(
        "ix_backup_status_records_occurred",
        "backup_status_records",
        ["occurred_at"],
    )

    # Service-only isolation (see module docstring).
    op.execute("ALTER TABLE public.backup_status_records ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON public.backup_status_records "
        f"FOR ALL TO PUBLIC USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
    )
    op.execute("ALTER TABLE public.backup_status_records FORCE ROW LEVEL SECURITY")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.backup_status_records "
        "TO oraone_app"
    )


def downgrade() -> None:
    # Dropping the table drops its policy and indexes with it.
    op.drop_table("backup_status_records")
