"""Hash share/invite tokens at rest.

Revision ID: 0073
Revises: 0072_escalation_first_reply

``conversations.share_token`` and ``organization_invitations.token`` held
raw bearer tokens: anyone with a database read (backup, replica, dump)
could open shared transcripts or accept team invitations. The application
now stores only the SHA-256 hex digest of each token and returns the raw
token once, at creation.

Existing rows are hashed in place, so already-issued share/invite links
keep working (the presented raw token is hashed before lookup). Both
columns are ``String(64)``, exactly the length of a SHA-256 hex digest, so
no column change is needed.

Downgrade cannot recover raw tokens from digests. It fails closed instead:
share links are cleared and pending invitations are revoked with their
stored digest replaced by a fresh unusable value, so no digest can ever be
presented as a token against the old plaintext-lookup code.
"""

import hashlib
import secrets
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0073"
down_revision: Union[str, None] = "0072_escalation_first_reply"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def upgrade() -> None:
    bind = op.get_bind()
    conversations = sa.table(
        "conversations",
        sa.column("id", sa.Uuid),
        sa.column("share_token", sa.String),
    )
    rows = bind.execute(
        sa.select(conversations.c.id, conversations.c.share_token).where(
            conversations.c.share_token.is_not(None)
        )
    ).fetchall()
    for row_id, raw_token in rows:
        bind.execute(
            conversations.update()
            .where(conversations.c.id == row_id)
            .values(share_token=_hash(raw_token))
        )

    invitations = sa.table(
        "organization_invitations",
        sa.column("id", sa.Uuid),
        sa.column("token", sa.String),
    )
    rows = bind.execute(sa.select(invitations.c.id, invitations.c.token)).fetchall()
    for row_id, raw_token in rows:
        bind.execute(
            invitations.update()
            .where(invitations.c.id == row_id)
            .values(token=_hash(raw_token))
        )


def downgrade() -> None:
    bind = op.get_bind()
    conversations = sa.table(
        "conversations",
        sa.column("share_token", sa.String),
        sa.column("shared_at", sa.DateTime(timezone=True)),
    )
    bind.execute(conversations.update().values(share_token=None, shared_at=None))

    invitations = sa.table(
        "organization_invitations",
        sa.column("id", sa.Uuid),
        sa.column("token", sa.String),
        sa.column("status", sa.String),
    )
    rows = bind.execute(sa.select(invitations.c.id, invitations.c.status)).fetchall()
    for row_id, status in rows:
        values = {"token": secrets.token_urlsafe(32)}
        if status == "pending":
            values["status"] = "revoked"
        bind.execute(
            invitations.update().where(invitations.c.id == row_id).values(**values)
        )
