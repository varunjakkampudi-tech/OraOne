"""Inbound call settling: actual duration and cost on the metering row.

Revision ID: 0095_inbound_call_settling
Revises: 0094_operational_alerts

Adds the settlement columns to ``inbound_call_usage`` (created in ``0089``):
``actual_duration_seconds``, ``actual_minutes`` (duration rounded up, what
the caps count once settled), ``settled_cost_inr`` with its ``cost_source``
(``provider`` when reported by the provider, ``estimated_rate`` when priced
at the configured estimated per-minute rate, both null when no rate is
configured), the final ``call_status``, and ``settled_at``. Existing rows
start unsettled, so their admission reservation keeps counting in full
until a call-end callback settles them.

A check constraint keeps each row either wholly unsettled or wholly
settled (cost may stay null on a settled row), so a partial settlement can
never be stored.

Row-level security is unchanged: ``inbound_call_usage`` keeps the
fail-closed ``tenant_isolation`` policy from ``0089`` (``ENABLE`` + ``FORCE``,
policy ``TO PUBLIC``, session-pinned tenant or explicit service context).
Adding columns does not widen that posture; no policy, grant or table is
created or altered here.

Downgrade drops the settlement columns, so settled actuals are lost and
every inbound call counts its full admission reservation against the caps
again. Export the columns first if the table holds live usage.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0095_inbound_call_settling"
down_revision: Union[str, None] = "0094_operational_alerts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = (
    "actual_duration_seconds",
    "actual_minutes",
    "settled_cost_inr",
    "cost_source",
    "call_status",
    "settled_at",
)

_CHECKS = (
    (
        "ck_inbound_call_usage_actual_duration",
        "actual_duration_seconds IS NULL OR actual_duration_seconds >= 0",
    ),
    (
        "ck_inbound_call_usage_actual_minutes",
        "actual_minutes IS NULL OR actual_minutes >= 0",
    ),
    (
        "ck_inbound_call_usage_settled_cost",
        "settled_cost_inr IS NULL OR settled_cost_inr >= 0",
    ),
    (
        "ck_inbound_call_usage_cost_source",
        "cost_source IS NULL OR cost_source IN ('provider', 'estimated_rate')",
    ),
    (
        "ck_inbound_call_usage_call_status",
        "call_status IS NULL OR call_status IN "
        "('completed', 'busy', 'no-answer', 'failed', 'canceled')",
    ),
    (
        "ck_inbound_call_usage_settlement",
        "(settled_at IS NULL AND actual_duration_seconds IS NULL "
        "AND actual_minutes IS NULL AND call_status IS NULL "
        "AND settled_cost_inr IS NULL AND cost_source IS NULL) "
        "OR (settled_at IS NOT NULL AND actual_duration_seconds IS NOT NULL "
        "AND actual_minutes IS NOT NULL AND call_status IS NOT NULL "
        "AND (settled_cost_inr IS NULL) = (cost_source IS NULL))",
    ),
)


def upgrade() -> None:
    op.add_column(
        "inbound_call_usage",
        sa.Column("actual_duration_seconds", sa.Integer(), nullable=True),
    )
    op.add_column(
        "inbound_call_usage",
        sa.Column("actual_minutes", sa.Integer(), nullable=True),
    )
    op.add_column(
        "inbound_call_usage",
        sa.Column("settled_cost_inr", sa.Numeric(12, 2), nullable=True),
    )
    op.add_column(
        "inbound_call_usage",
        sa.Column("cost_source", sa.String(16), nullable=True),
    )
    op.add_column(
        "inbound_call_usage",
        sa.Column("call_status", sa.String(32), nullable=True),
    )
    op.add_column(
        "inbound_call_usage",
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
    )
    for name, condition in _CHECKS:
        op.create_check_constraint(name, "inbound_call_usage", condition)


def downgrade() -> None:
    for name, _condition in reversed(_CHECKS):
        op.drop_constraint(name, "inbound_call_usage", type_="check")
    for column in reversed(_COLUMNS):
        op.drop_column("inbound_call_usage", column)
