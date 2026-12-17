"""Widen webhook signing-secret column for encryption at rest.

Revision ID: 0075
Revises: 0074

``webhook_endpoints.secret`` now stores a Fernet token instead of the raw
``whsec_...`` signing secret. A Fernet token for a 54-character secret is
about 140 characters, so the column widens from String(80) to String(255).

Existing plaintext rows are left untouched by this migration: the
application still reads them (legacy fallback) and lazily re-encrypts each
row on its next delivery, so no secret is rotated or invalidated here.
Downgrading narrows the column again and would fail/truncate if encrypted
values are present — rotate secrets back to plaintext is not supported.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0075"
down_revision: Union[str, None] = "0074"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "webhook_endpoints",
        "secret",
        existing_type=sa.String(80),
        type_=sa.String(255),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "webhook_endpoints",
        "secret",
        existing_type=sa.String(255),
        type_=sa.String(80),
        existing_nullable=False,
    )
