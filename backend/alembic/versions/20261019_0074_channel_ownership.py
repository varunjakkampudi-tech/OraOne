"""Channel identifier ownership + cheap agent model default.

Revision ID: 0074
Revises: 0073

Adds to ``agent_channels``:

* ``routing_identifier`` — the canonical claimed inbound identifier
  (WhatsApp ``phone_number_id``, Instagram account id, voice number, or
  inbound email address), backfilled from ``configuration`` /
  ``phone_number``.
* a UNIQUE constraint on ``(channel, routing_identifier)`` so two tenants
  can never claim the same identifier, even racing.
* ``identifier_verified`` / ``identifier_verified_at`` — ownership proof
  state. Existing bindings start **unverified** and inbound webhooks stop
  routing to them until ownership is proven (Meta Graph check for
  WhatsApp/Instagram, delivered-code entry for email/voice). This is a
  deliberate fail-closed default: previously any tenant could claim
  another business's identifiers first-come-first-served.
* ``verification_challenge_hash`` / ``verification_challenge_expires_at``
  for the delivered-code proof (hash only, never the plaintext code).

Duplicate handling: if existing rows already claim the same identifier,
this migration **fails** with a clear message and changes nothing (the
transaction rolls back). Tenant data is never silently deleted or merged.
Resolve duplicates manually first; find them with::

    SELECT channel,
           COALESCE(configuration->>'phone_number_id',
                    configuration->>'instagram_account_id',
                    configuration->>'inbound_address',
                    phone_number) AS identifier,
           count(*)
    FROM agent_channels
    WHERE channel IN ('whatsapp', 'instagram', 'email', 'voice')
    GROUP BY 1, 2
    HAVING count(*) > 1;

Also changes the ``agents.model`` column default from the premium model
to the cheap catalogue default. Existing rows keep their chosen model;
plan entitlement is enforced at runtime.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0074"
down_revision: Union[str, None] = "0073"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CHEAP_MODEL = "google/gemini-2.5-flash"
_PREMIUM_MODEL = "openai/gpt-5.5"


def upgrade() -> None:
    op.add_column(
        "agent_channels",
        sa.Column("routing_identifier", sa.String(254), nullable=True),
    )
    op.add_column(
        "agent_channels",
        sa.Column(
            "identifier_verified",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )
    op.add_column(
        "agent_channels",
        sa.Column("identifier_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "agent_channels",
        sa.Column("verification_challenge_hash", sa.String(64), nullable=True),
    )
    op.add_column(
        "agent_channels",
        sa.Column(
            "verification_challenge_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    # Backfill the canonical identifier from where it was stored before.
    op.execute(
        """
        UPDATE agent_channels
        SET routing_identifier = CASE channel
            WHEN 'whatsapp' THEN configuration->>'phone_number_id'
            WHEN 'instagram' THEN configuration->>'instagram_account_id'
            WHEN 'email' THEN lower(configuration->>'inbound_address')
            WHEN 'voice' THEN phone_number
            ELSE NULL
        END
        WHERE channel IN ('whatsapp', 'instagram', 'email', 'voice')
        """
    )

    # Fail closed on pre-existing duplicate claims: never delete or merge
    # tenant bindings silently. The operator resolves them (see module
    # docstring for the pre-check query) and re-runs the migration.
    bind = op.get_bind()
    duplicates = bind.execute(
        sa.text(
            """
            SELECT channel, routing_identifier, count(*) AS claims
            FROM agent_channels
            WHERE routing_identifier IS NOT NULL
            GROUP BY channel, routing_identifier
            HAVING count(*) > 1
            ORDER BY channel, routing_identifier
            """
        )
    ).fetchall()
    if duplicates:
        summary = "; ".join(
            f"{row.channel} identifier claimed {row.claims} times" for row in duplicates
        )
        raise RuntimeError(
            "Cannot add the channel identifier unique constraint: duplicate "
            f"routing identifier claims exist ({summary}). No data was "
            "changed. Resolve the duplicate agent_channels rows manually "
            "(see the pre-check query in this migration's docstring), then "
            "re-run the migration."
        )

    op.create_unique_constraint(
        "uq_agent_channels_routing_identifier",
        "agent_channels",
        ["channel", "routing_identifier"],
    )

    op.alter_column(
        "agents",
        "model",
        existing_type=sa.String(80),
        server_default=_CHEAP_MODEL,
    )


def downgrade() -> None:
    op.alter_column(
        "agents",
        "model",
        existing_type=sa.String(80),
        server_default=_PREMIUM_MODEL,
    )
    op.drop_constraint(
        "uq_agent_channels_routing_identifier", "agent_channels", type_="unique"
    )
    op.drop_column("agent_channels", "verification_challenge_expires_at")
    op.drop_column("agent_channels", "verification_challenge_hash")
    op.drop_column("agent_channels", "identifier_verified_at")
    op.drop_column("agent_channels", "identifier_verified")
    op.drop_column("agent_channels", "routing_identifier")
