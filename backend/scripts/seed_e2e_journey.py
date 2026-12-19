"""Seed the existing account the real-backend journey signs in as.

The journey (``e2e/journey.spec.ts``) never registers: sign-up may be closed
by the legal gate, and creating an account needs terms acceptance. It signs
in with an emailed code instead, so CI needs one pre-existing, active,
email-verified account. That is all this script creates — no password (the
journey is passwordless), no organization or workspace (sign-in provisions
the identity, and the journey creates its own workspace), and no plan grant
(CI runs with free access on, like local development).

The address comes from ``E2E_JOURNEY_EMAIL`` (default
``journey@example.test``) so the workflow and the spec read the same value.
Re-running is safe: the account's role, status and verified flag are reset.

Refuses to run unless ``ENVIRONMENT`` is explicitly ``development``, the
same guard as ``seed_dev_users.py``, so this account can never be seeded on
a server.

Usage (from the ``backend`` folder, after ``alembic upgrade head``):

    ENVIRONMENT=development E2E_JOURNEY_EMAIL=journey@example.test \\
        python scripts/seed_e2e_journey.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

# Importing settings loads backend/.env, so ENVIRONMENT below sees the same
# values the API would.
from app.core.config import settings  # noqa: E402,F401
from app.database import session as db  # noqa: E402
from app.database.models.user import User, UserRole, UserStatus  # noqa: E402

DEFAULT_EMAIL = "journey@example.test"


async def seed(email: str) -> None:
    """Upsert the journey account as an active, verified regular user."""
    db.init_engine()
    assert db.AsyncSessionLocal is not None
    async with db.AsyncSessionLocal() as session:
        user = await session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                auth_subject=str(uuid.uuid4()),
                email=email,
                full_name="Journey User",
            )
            session.add(user)
        user.full_name = "Journey User"
        user.role = UserRole.user
        user.status = UserStatus.active
        user.is_email_verified = True
        # Passwordless by design: no password hash, so only the emailed
        # code can sign this account in.
        user.password_hash = None
        await session.commit()
    await db.dispose_engine()
    print(f"seeded journey account {email} (active, email verified, no password)")


def main() -> int:
    """Entry point. Returns a process exit code."""
    environment = os.environ.get("ENVIRONMENT", "").strip().lower()
    if environment != "development":
        print(
            "Refusing to seed: ENVIRONMENT must be explicitly 'development' "
            f"(got {environment or 'unset'!r}).",
            file=sys.stderr,
        )
        return 1
    email = os.environ.get("E2E_JOURNEY_EMAIL", "").strip().lower() or DEFAULT_EMAIL
    if "@" not in email:
        print(f"E2E_JOURNEY_EMAIL is not an email address: {email!r}", file=sys.stderr)
        return 1
    asyncio.run(seed(email))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
