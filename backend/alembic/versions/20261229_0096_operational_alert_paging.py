"""Operational alert paging: latest delivery attempt on the alert row.

Revision ID: 0096_operational_alert_paging
Revises: 0095_inbound_call_settling

Adds the operator-paging columns to ``operational_alerts`` (created in
``0094``): when the latest paging attempt was claimed
(``last_paged_at``), what it announced (``last_page_event``:
firing / escalated / reminder / resolved), how it ended
(``last_page_status``: pending / sent / failed / not_configured, with
the receiver's HTTP status and a short failure reason), the severity
it announced, and how many attempts have actually been sent to the
webhook (``page_count``). The webhook URL itself is configuration and
is never stored — it may carry a secret in its path.

Existing rows start with no paging attempt recorded, which is the
honest state: alerts recorded before this migration were never paged.
The next evaluation pages a still-firing alert once the webhook is
configured, subject to the paging cooldown.

Row-level security is unchanged: ``operational_alerts`` keeps the
service-only ``tenant_isolation`` policy from ``0094`` (``ENABLE`` +
``FORCE``, policy ``TO PUBLIC``, explicit ``app.bypass_rls = 'on'``
service context only). Adding columns does not widen that posture; no
policy, grant or table is created or altered here.

Downgrade drops the paging columns, so delivery history is lost and a
still-firing alert may page again after the next upgrade. Export the
columns first if the table holds live delivery history.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0096_operational_alert_paging"
down_revision: Union[str, None] = "0095_inbound_call_settling"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "operational_alerts",
        sa.Column("last_paged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "operational_alerts",
        sa.Column("last_page_status", sa.String(16), nullable=True),
    )
    op.add_column(
        "operational_alerts",
        sa.Column("last_page_event", sa.String(16), nullable=True),
    )
    op.add_column(
        "operational_alerts",
        sa.Column("last_paged_severity", sa.String(16), nullable=True),
    )
    op.add_column(
        "operational_alerts",
        sa.Column("last_page_http_status", sa.Integer(), nullable=True),
    )
    op.add_column(
        "operational_alerts",
        sa.Column("last_page_error", sa.String(255), nullable=True),
    )
    op.add_column(
        "operational_alerts",
        sa.Column(
            "page_count",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_check_constraint(
        "ck_operational_alerts_last_page_status",
        "operational_alerts",
        "last_page_status IS NULL OR last_page_status IN "
        "('pending', 'sent', 'failed', 'not_configured')",
    )
    op.create_check_constraint(
        "ck_operational_alerts_last_page_event",
        "operational_alerts",
        "last_page_event IS NULL OR last_page_event IN "
        "('firing', 'escalated', 'reminder', 'resolved')",
    )
    op.create_check_constraint(
        "ck_operational_alerts_page_count",
        "operational_alerts",
        "page_count >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_operational_alerts_page_count",
        "operational_alerts",
        type_="check",
    )
    op.drop_constraint(
        "ck_operational_alerts_last_page_event",
        "operational_alerts",
        type_="check",
    )
    op.drop_constraint(
        "ck_operational_alerts_last_page_status",
        "operational_alerts",
        type_="check",
    )
    op.drop_column("operational_alerts", "page_count")
    op.drop_column("operational_alerts", "last_page_error")
    op.drop_column("operational_alerts", "last_page_http_status")
    op.drop_column("operational_alerts", "last_paged_severity")
    op.drop_column("operational_alerts", "last_page_event")
    op.drop_column("operational_alerts", "last_page_status")
    op.drop_column("operational_alerts", "last_paged_at")
