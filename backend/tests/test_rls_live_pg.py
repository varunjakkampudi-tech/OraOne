"""Live PostgreSQL proof that the RLS policies actually bite.

The stage 0-3 tests pin the migrations as data; this suite proves the
behaviour against a real PostgreSQL (CI provides pgvector/pg16 and runs
``alembic upgrade head`` before pytest; locally it skips when Postgres is
unreachable, matching the other DB-backed suites).

It seeds two tenants as the owner role, then switches each transaction
to ``oraone_app`` with ``SET LOCAL ROLE`` (works from the superuser
despite ``NOLOGIN``; ``NOBYPASSRLS`` + ``TO oraone_app`` policies bite,
no password needed) and drives the real ``app.database.rls`` stamp
helpers. This is the direct proof required before the cutover in
``docs/security/ROW-LEVEL-SECURITY.md``: unstamped reads zero tenant
rows, a wrong-tenant session cannot read or write another tenant's
rows, the service context can, and the pin survives a commit.
"""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


def _postgres_reachable() -> bool:
    import asyncpg

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        return False
    dsn = url.replace("postgresql+asyncpg://", "postgresql://").replace(
        "postgresql+psycopg2://", "postgresql://"
    )

    async def _probe() -> bool:
        try:
            conn = await asyncio.wait_for(asyncpg.connect(dsn), timeout=3)
            await conn.close()
            return True
        except Exception:
            return False

    try:
        return asyncio.run(_probe())
    except RuntimeError:
        return False


REQUIRES_DB = pytest.mark.skipif(
    not _postgres_reachable(),
    reason="Postgres is not reachable from this host.",
)


def _engine():
    url = os.environ["DATABASE_URL"]
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return create_async_engine(url)


async def _seed(session: AsyncSession, suffix: str):
    """Two users/orgs/agents as the owner role; returns their ids."""
    ids = {}
    for label in ("a", "b"):
        user_id, org_id, agent_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        await session.execute(
            text(
                "INSERT INTO users (id, auth_subject, email, full_name, role, status) "
                "VALUES (:id, :sub, :email, 'RLS Proof', 'user', 'active')"
            ),
            {
                "id": user_id,
                "sub": f"rls-proof-{label}-{suffix}",
                "email": f"rls-proof-{label}-{suffix}@example.test",
            },
        )
        await session.execute(
            text(
                "INSERT INTO organizations (id, name, slug, plan, owner_user_id) "
                "VALUES (:id, :name, :slug, 'free', :owner)"
            ),
            {
                "id": org_id,
                "name": f"RLS Proof {label}",
                "slug": f"rls-proof-{label}-{suffix}",
                "owner": user_id,
            },
        )
        await session.execute(
            text(
                "INSERT INTO agents "
                "(id, organization_id, name, type, status, model) "
                "VALUES (:id, :org, :name, 'chat', 'draft', 'test-model')"
            ),
            {"id": agent_id, "org": org_id, "name": f"agent-{label}-{suffix}"},
        )
        ids[label] = (user_id, org_id, agent_id)
    await session.commit()
    return ids


async def _cleanup(session: AsyncSession, ids) -> None:
    for user_id, org_id, _agent_id in ids.values():
        await session.execute(
            text("DELETE FROM organizations WHERE id = :id"), {"id": org_id}
        )
        await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
    await session.commit()


async def _agent_names(session: AsyncSession, suffix: str) -> list[str]:
    # Scoped to this run's suffix: other DB-backed suites share the CI
    # database and may leave agent rows behind.
    rows = await session.execute(
        text("SELECT name FROM agents WHERE name LIKE :pattern ORDER BY name"),
        {"pattern": f"agent-%-{suffix}"},
    )
    return [row[0] for row in rows]


@REQUIRES_DB
@pytest.mark.asyncio
async def test_rls_policies_bite_as_oraone_app():
    from app.database.rls import (
        clear_rls_context,
        stamp_org_context,
        stamp_service_context,
        stamp_user_context,
    )

    engine = _engine()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid.uuid4().hex[:12]
    async with factory() as session:
        ids = await _seed(session, suffix)
    user_a, org_a, _agent_a = ids["a"]
    _user_b, org_b, _agent_b = ids["b"]
    try:
        async with factory() as session:
            # Unstamped: zero tenant rows.
            await session.execute(text("SET LOCAL ROLE oraone_app"))
            assert await _agent_names(session, suffix) == []
            await session.rollback()

            # Tenant A stamp: sees A only.
            await session.execute(text("SET LOCAL ROLE oraone_app"))
            await stamp_org_context(session, organization_id=org_a, user_id=user_a)
            assert await _agent_names(session, suffix) == [f"agent-a-{suffix}"]

            # Wrong-tenant write is rejected by WITH CHECK.
            with pytest.raises(DBAPIError):
                await session.execute(
                    text(
                        "INSERT INTO agents "
                        "(id, organization_id, name, type, status, model) "
                        "VALUES (:id, :org, 'agent-x', 'chat', 'draft', "
                        "'test-model')"
                    ),
                    {"id": uuid.uuid4(), "org": org_b},
                )
            await session.rollback()

            # Pin survives commit (after_begin re-stamp). SET LOCAL ROLE
            # itself is transaction-local, so re-apply it as the login
            # role would already be oraone_app after cutover.
            await session.execute(text("SET LOCAL ROLE oraone_app"))
            await stamp_org_context(session, organization_id=org_a, user_id=user_a)
            await session.commit()
            await session.execute(text("SET LOCAL ROLE oraone_app"))
            assert await _agent_names(session, suffix) == [f"agent-a-{suffix}"]
            await session.rollback()

            # User-only context: own identity row, no tenant rows.
            await session.execute(text("SET LOCAL ROLE oraone_app"))
            await stamp_user_context(session, user_id=user_a)
            rows = await session.execute(
                text("SELECT email FROM users WHERE email LIKE 'rls-proof-%'")
            )
            assert [row[0] for row in rows] == [f"rls-proof-a-{suffix}@example.test"]
            assert await _agent_names(session, suffix) == []
            await session.rollback()

            # Service context: both tenants.
            await session.execute(text("SET LOCAL ROLE oraone_app"))
            await stamp_service_context(session, reason="rls_live_proof")
            assert await _agent_names(session, suffix) == [
                f"agent-a-{suffix}",
                f"agent-b-{suffix}",
            ]

            # Clearing returns to zero rows.
            await clear_rls_context(session)
            assert await _agent_names(session, suffix) == []
            await session.rollback()
    finally:
        async with factory() as session:
            await _cleanup(session, ids)
        await engine.dispose()
