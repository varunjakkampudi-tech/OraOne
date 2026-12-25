"""Backfill document_chunks.organization_id and make it NOT NULL.

Revision ID: 0088_chunks_org_not_null
Revises: 0087_booking_notification_log

RLS cutover step 2 (``docs/security/ROW-LEVEL-SECURITY.md``): the
``tenant_isolation`` policy on ``document_chunks`` matches
``organization_id = app_current_org_id()``, so a legacy chunk with a
NULL organization would be invisible to its own tenant the moment the
application switches to the non-owner ``oraone_app`` role. Both chunk
creation sites already stamp the organization (document pipeline from
``documents.organization_id``, website crawler from
``websites.organization_id``); this migration repairs any older rows
from their parent and then tightens the column so a NULL can never
come back.

Backfill order: uploaded-document chunks from ``documents``, crawled
chunks from ``website_pages``. A chunk still NULL after
both joins has no reachable parent (both parent ids NULL, or a parent
row without an organization) and can never be served to any tenant;
it is deleted rather than left as permanently invisible data. The
count deleted is not logged with content — the rows are unreachable
by construction.

Downgrade only relaxes the column back to nullable. Deleted orphan
rows and the distinction between originally-stamped and backfilled
rows cannot be restored.

The revision id is deliberately short: Alembic stores it in
``alembic_version.version_num`` VARCHAR(32), so an id over 32
characters fails the upgrade when the version row is written.

Before upgrading a database that already holds chunks, run the
read-only ``ORPHAN_REPORT_SQL`` below as a dry run: it counts, in
backfill order, how many NULL-organization chunks each parent would
repair and how many orphans the upgrade would delete. It changes
nothing; record its output with the deploy notes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0088_chunks_org_not_null"
down_revision: Union[str, None] = "0087_booking_notification_log"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BACKFILL_FROM_DOCUMENTS = """
UPDATE public.document_chunks AS chunk
SET organization_id = doc.organization_id
FROM public.documents AS doc
WHERE chunk.organization_id IS NULL
  AND chunk.document_id = doc.id
"""

BACKFILL_FROM_WEBSITES = """
UPDATE public.document_chunks AS chunk
SET organization_id = page.organization_id
FROM public.website_pages AS page
WHERE chunk.organization_id IS NULL
  AND chunk.website_page_id = page.id
"""

DELETE_ORPHANS = """
DELETE FROM public.document_chunks
WHERE organization_id IS NULL
"""

# Read-only dry run for operators (see module docstring). Categories
# are mutually exclusive and follow the backfill order above, so
# backfill_from_documents + backfill_from_websites + orphans_to_delete
# equals null_organization_chunks.
ORPHAN_REPORT_SQL = """
SELECT
    count(*) AS null_organization_chunks,
    count(*) FILTER (
        WHERE doc.organization_id IS NOT NULL
    ) AS backfill_from_documents,
    count(*) FILTER (
        WHERE doc.organization_id IS NULL
          AND page.organization_id IS NOT NULL
    ) AS backfill_from_websites,
    count(*) FILTER (
        WHERE doc.organization_id IS NULL
          AND page.organization_id IS NULL
    ) AS orphans_to_delete
FROM public.document_chunks AS chunk
LEFT JOIN public.documents AS doc
    ON chunk.document_id = doc.id
LEFT JOIN public.website_pages AS page
    ON chunk.website_page_id = page.id
WHERE chunk.organization_id IS NULL
"""


def upgrade() -> None:
    op.execute(BACKFILL_FROM_DOCUMENTS)
    op.execute(BACKFILL_FROM_WEBSITES)
    op.execute(DELETE_ORPHANS)
    op.alter_column(
        "document_chunks",
        "organization_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "document_chunks",
        "organization_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )


# Referenced so static contract tests can pin the column type without
# importing the ORM models.
COLUMN_TYPE = sa.UUID
