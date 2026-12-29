"""Request bucket latency: measured response durations per UTC hour.

Revision ID: 0097_request_bucket_latency
Revises: 0096_operational_alert_paging

Adds aggregate latency columns to ``request_hourly_buckets`` (created
in ``0091``): ``latency_sample_count`` (responses that carried a
middleware-measured duration), ``latency_total_ms`` (their summed
milliseconds) and ``latency_max_ms`` (the slowest single response).
Workers accumulate these beside the request/error counts and flush
them in the same atomic bucket upsert
(``app.services.request_buckets``), so the latency-breach alert
evaluator can measure a platform-wide average response duration over
the trailing hourly buckets instead of one worker's in-process
histogram. Aggregates only — no path, actor or tenant data.

Existing rows start at zero samples, which is the honest state:
durations were not recorded before this migration, so a window that
predates it reports insufficient latency data rather than a
fabricated average. Samples accumulate from the first flush after
deploy.

Row-level security is unchanged: ``request_hourly_buckets`` keeps the
service-only ``tenant_isolation`` policy from ``0091`` (``ENABLE`` +
``FORCE``, policy ``TO PUBLIC``, explicit ``app.bypass_rls = 'on'``
service context only). Adding columns does not widen that posture;
no policy, grant or table is created or altered here.

Downgrade drops the latency columns, so recorded duration history is
lost and latency alerting returns to insufficient data after the next
upgrade until samples accumulate again. Export the columns first if
the table holds live history.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0097_request_bucket_latency"
down_revision: Union[str, None] = "0096_operational_alert_paging"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "request_hourly_buckets",
        sa.Column(
            "latency_sample_count",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "request_hourly_buckets",
        sa.Column(
            "latency_total_ms",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "request_hourly_buckets",
        sa.Column(
            "latency_max_ms",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_check_constraint(
        "ck_request_hourly_buckets_latency_samples",
        "request_hourly_buckets",
        "latency_sample_count >= 0 AND latency_sample_count <= total_requests",
    )
    op.create_check_constraint(
        "ck_request_hourly_buckets_latency_ms",
        "request_hourly_buckets",
        "latency_total_ms >= 0 AND latency_max_ms >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_request_hourly_buckets_latency_ms",
        "request_hourly_buckets",
        type_="check",
    )
    op.drop_constraint(
        "ck_request_hourly_buckets_latency_samples",
        "request_hourly_buckets",
        type_="check",
    )
    op.drop_column("request_hourly_buckets", "latency_max_ms")
    op.drop_column("request_hourly_buckets", "latency_total_ms")
    op.drop_column("request_hourly_buckets", "latency_sample_count")
