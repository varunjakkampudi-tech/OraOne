"""Widget lead/escalation dedupe enforced by the database.

Revision ID: 0084_widget_dedupe_constraints
Revises: 0083_conversation_share_expiry

Repeat widget submissions were deduped by look-up only, so two requests
arriving at the same moment could both miss the look-up and create
duplicate leads/escalations (and duplicate owner notifications). This
migration adds the missing dedupe keys and partial unique indexes:

- ``leads.widget_session_id`` + one open lead per visitor session with
  no conversation (won/lost leads are closed history and do not block a
  new enquiry), and one live lead per conversation.
- ``escalations.widget_session_id`` + one open escalation per visitor
  session with no conversation (the conversation case already has its
  index from migration 0068).

Existing stamps are backfilled: leads from ``extra.widget_session_id``,
escalations from the escalation widget event that recorded their id.
Duplicates that already exist are closed before the indexes are
created, keeping the newest row: older duplicate leads are soft-deleted
(recoverable) and older duplicate escalations are resolved with an
internal note, matching migration 0068. Downgrade drops the indexes and
columns only; closed duplicates stay closed.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0084_widget_dedupe_constraints"
down_revision: Union[str, None] = "0083_conversation_share_expiry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID_PATTERN = (
    "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def upgrade() -> None:
    op.add_column(
        "leads",
        sa.Column(
            "widget_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("widget_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "escalations",
        sa.Column(
            "widget_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("widget_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    # Backfill the lead stamp recorded in ``extra``. Only well-formed
    # ids that still name a real visitor session are stamped.
    op.execute(
        f"""
        UPDATE leads AS l
        SET widget_session_id = (l.extra ->> 'widget_session_id')::uuid
        WHERE l.conversation_id IS NULL
          AND l.widget_session_id IS NULL
          AND l.extra ->> 'widget_session_id' ~ '{_UUID_PATTERN}'
          AND EXISTS (
              SELECT 1 FROM widget_sessions AS ws
              WHERE ws.id = (l.extra ->> 'widget_session_id')::uuid
          )
        """
    )
    # Backfill the escalation stamp from the event that recorded the
    # escalation id for its session (newest such event wins).
    op.execute(
        f"""
        UPDATE escalations AS e
        SET widget_session_id = latest.session_id
        FROM (
            SELECT DISTINCT ON (metadata ->> 'escalation_id')
                   (metadata ->> 'escalation_id')::uuid AS escalation_id,
                   session_id
            FROM widget_events
            WHERE event = 'escalation'
              AND session_id IS NOT NULL
              AND metadata ->> 'escalation_id' ~ '{_UUID_PATTERN}'
            ORDER BY metadata ->> 'escalation_id', created_at DESC
        ) AS latest
        WHERE e.id = latest.escalation_id
          AND e.conversation_id IS NULL
          AND e.widget_session_id IS NULL
        """
    )

    # Close pre-existing duplicates, keeping the newest row per key.
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY conversation_id ORDER BY created_at DESC
                   ) AS rn
            FROM leads
            WHERE conversation_id IS NOT NULL AND deleted_at IS NULL
        )
        UPDATE leads AS l
        SET deleted_at = now()
        FROM ranked AS r
        WHERE l.id = r.id AND r.rn > 1
        """
    )
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY widget_session_id ORDER BY created_at DESC
                   ) AS rn
            FROM leads
            WHERE widget_session_id IS NOT NULL
              AND conversation_id IS NULL
              AND deleted_at IS NULL
              AND status NOT IN ('won', 'lost')
        )
        UPDATE leads AS l
        SET deleted_at = now()
        FROM ranked AS r
        WHERE l.id = r.id AND r.rn > 1
        """
    )
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY widget_session_id ORDER BY created_at DESC
                   ) AS rn
            FROM escalations
            WHERE widget_session_id IS NOT NULL
              AND conversation_id IS NULL
              AND status <> 'resolved'
        )
        UPDATE escalations AS e
        SET status = 'resolved',
            resolved_at = now(),
            internal_notes = e.internal_notes || jsonb_build_array(
                jsonb_build_object(
                    'at', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"+00:00"'),
                    'user_id', 'system',
                    'text', 'Closed as a duplicate of a newer open escalation for this visitor session.'
                )
            )
        FROM ranked AS r
        WHERE e.id = r.id AND r.rn > 1
        """
    )

    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_one_per_conversation
        ON leads (conversation_id)
        WHERE conversation_id IS NOT NULL AND deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_one_open_per_widget_session
        ON leads (widget_session_id)
        WHERE widget_session_id IS NOT NULL
          AND conversation_id IS NULL
          AND deleted_at IS NULL
          AND status NOT IN ('won', 'lost')
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_escalations_one_open_per_widget_session
        ON escalations (widget_session_id)
        WHERE widget_session_id IS NOT NULL
          AND conversation_id IS NULL
          AND status <> 'resolved'
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_escalations_one_open_per_widget_session")
    op.execute("DROP INDEX IF EXISTS uq_leads_one_open_per_widget_session")
    op.execute("DROP INDEX IF EXISTS uq_leads_one_per_conversation")
    op.drop_column("escalations", "widget_session_id")
    op.drop_column("leads", "widget_session_id")
