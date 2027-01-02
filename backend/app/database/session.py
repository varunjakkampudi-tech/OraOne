"""Async SQLAlchemy engine + session management.

The engine is created lazily on first use so the FastAPI app can boot
even when the database is unreachable (e.g. a database on a private network
the app cannot reach). Routes that actually need the DB will fail
fast with a clear error; everything else keeps working.
"""

from __future__ import annotations

import contextlib
import logging
import os
from typing import AsyncGenerator, Optional

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.database.rls import install_rls_listeners

# Re-stamp the RLS tenant context after every commit on a session
# (transaction-local set_config does not survive COMMIT). See
# app.database.rls and docs/security/ROW-LEVEL-SECURITY.md.
install_rls_listeners()

log = logging.getLogger(__name__)


def _build_url() -> str:
    """Prefer DATABASE_URL; otherwise compose from DB_* parts."""
    url = os.environ.get("DATABASE_URL")
    if url:
        return url
    host = os.environ.get("DB_HOST")
    port = os.environ.get("DB_PORT", "5432")
    user = os.environ.get("DB_USER")
    password = os.environ.get("DB_PASSWORD")
    name = os.environ.get("DB_NAME")
    if not all([host, user, password, name]):
        raise RuntimeError(
            "Postgres is not configured. Set DATABASE_URL or DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME."
        )
    return f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{name}"


def _pool_setting(env_key: str, default: int, *, minimum: int) -> int:
    """Parse a pool sizing env var; invalid/too-small values use the default.

    A mistyped value must never silently become an unbounded (or zero)
    pool. Defaults are deliberately small: every gunicorn worker and the
    background worker process owns its own pool, so per-process
    ``pool_size + max_overflow`` multiplies across processes and must stay
    well under Postgres ``max_connections`` (60 in docker-compose.prod.yml:
    GUNICORN_WORKERS is pinned to 2 for the backend's 1.0 CPU / 1G limits,
    so 2 API workers + 1 background worker + migrations, at the 2 + 3
    default, peak at 20 connections).
    """
    raw = os.environ.get(env_key, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        log.warning("ignoring invalid %s=%r; using %d", env_key, raw, default)
        return default
    if value < minimum:
        log.warning(
            "ignoring %s=%d below minimum %d; using %d",
            env_key,
            value,
            minimum,
            default,
        )
        return default
    return value


def statement_timeout_settings() -> dict[str, str]:
    """Postgres server-side timeouts (asyncpg ``server_settings``).

    Without these, one slow or lock-blocked query holds a pooled connection
    indefinitely — and the per-process pool is only 2 + 3, so a handful of
    stuck queries starve every other request in that worker until
    ``pool_timeout`` starts failing them. Defaults: a statement may run
    30 s, wait 5 s for a row lock, and sit idle-in-transaction 60 s.
    Each is env-tunable in milliseconds; ``0`` disables that timeout.
    Migrations use their own engine (alembic) and are unaffected.
    """
    settings: dict[str, str] = {}
    for env_key, pg_name, default_ms in (
        ("DB_STATEMENT_TIMEOUT_MS", "statement_timeout", 30_000),
        ("DB_LOCK_TIMEOUT_MS", "lock_timeout", 5_000),
        (
            "DB_IDLE_IN_TRANSACTION_TIMEOUT_MS",
            "idle_in_transaction_session_timeout",
            60_000,
        ),
    ):
        raw = os.environ.get(env_key, "").strip()
        try:
            value = int(raw) if raw else default_ms
        except ValueError:
            log.warning("ignoring invalid %s=%r; using %d", env_key, raw, default_ms)
            value = default_ms
        if value < 0:
            log.warning("ignoring negative %s=%d; using %d", env_key, value, default_ms)
            value = default_ms
        if value > 0:
            settings[pg_name] = str(value)
    return settings


def pool_settings() -> dict[str, int]:
    """Effective per-process pool sizing (env-driven, small defaults)."""
    return {
        "pool_size": _pool_setting("DB_POOL_SIZE", 2, minimum=1),
        "max_overflow": _pool_setting("DB_MAX_OVERFLOW", 3, minimum=0),
        "pool_timeout": _pool_setting("DB_POOL_TIMEOUT_SECONDS", 10, minimum=1),
        "pool_recycle": _pool_setting("DB_POOL_RECYCLE_SECONDS", 1800, minimum=60),
    }


engine: Optional[AsyncEngine] = None
AsyncSessionLocal: Optional[async_sessionmaker[AsyncSession]] = None


def init_engine(echo: bool = False) -> AsyncEngine:
    """Create the engine + sessionmaker. Idempotent."""
    global engine, AsyncSessionLocal
    if engine is not None:
        return engine
    url = _build_url()
    sizing = pool_settings()
    engine = create_async_engine(
        url,
        echo=echo,
        pool_pre_ping=True,
        pool_size=sizing["pool_size"],
        max_overflow=sizing["max_overflow"],
        pool_timeout=sizing["pool_timeout"],
        pool_recycle=sizing["pool_recycle"],
        # Fail fast (5 s) instead of waiting on a private-VPC IP for 60+ s.
        # server_settings bound how long a statement/lock/idle transaction
        # may hold one of the few pooled connections (see
        # statement_timeout_settings).
        connect_args={"timeout": 5, "server_settings": statement_timeout_settings()},
    )
    AsyncSessionLocal = async_sessionmaker(
        engine,
        expire_on_commit=False,
        class_=AsyncSession,
    )
    log.info("Postgres engine initialised (url=%s pool=%s)", _redact(url), sizing)
    return engine


def _redact(url: str) -> str:
    """Hide password in a SQLAlchemy URL for logs."""
    try:
        from sqlalchemy.engine.url import make_url

        u = make_url(url)
        return str(u.set(password="***" if u.password else None))
    except Exception:
        return "<unparseable>"


async def dispose_engine() -> None:
    """Cleanly close the pool on shutdown."""
    global engine, AsyncSessionLocal
    if engine is not None:
        await engine.dispose()
        engine = None
        AsyncSessionLocal = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an `AsyncSession`."""
    if AsyncSessionLocal is None:
        init_engine()
    assert AsyncSessionLocal is not None  # narrow for type-checkers
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


@contextlib.asynccontextmanager
async def session_scope() -> AsyncGenerator[AsyncSession, None]:
    """Standalone session for background tasks; commits on success, rolls back on error."""
    if AsyncSessionLocal is None:
        init_engine()
    assert AsyncSessionLocal is not None
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
