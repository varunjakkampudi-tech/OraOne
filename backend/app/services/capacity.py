"""Capacity estimation model and connection-budget guard.

The numbers that size this deployment used to live only as comments in
``docker-compose.prod.yml`` and ``app/database/session.py`` (2 API workers,
per-process pool 2 + 3, Postgres ``max_connections`` 60). Comments cannot
fail a boot, so an operator could raise ``GUNICORN_WORKERS`` or the pool
sizes past what Postgres accepts and only find out under load, as
connection-refused errors. This module makes the arithmetic executable:

- :func:`connection_budget` — peak Postgres connections for a process/pool
  layout, and whether it stays inside a safe share of ``max_connections``.
- :func:`capacity_problems` — the same check over environment values, wired
  into ``app.core.startup_checks`` so production refuses an oversized layout.
- :func:`required_concurrency` / :func:`max_requests_per_second` — Little's
  law (``concurrency = rate x latency``), for sizing workers/pools from a
  target request rate and a measured latency, or the reverse.
- :func:`storage_bytes` / :func:`embedding_bytes` / :func:`redis_bytes` —
  first-order growth estimates for rows, pgvector embeddings and Redis keys.

Everything here is a pure function of its arguments: no I/O, no settings
import, so it is unit-testable and safe to call from startup checks. The
worked numbers for the current single-host deployment, and the triggers at
which sharding / Kafka / a cache cluster become worth their cost, are in
``docs/architecture/SYSTEM-DESIGN.md``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

#: Fraction of Postgres ``max_connections`` the application pools may claim
#: at peak. The rest is headroom for migrations, admin sessions, backups and
#: the superuser-reserved slots Postgres keeps for itself.
MAX_CONNECTION_SHARE = 0.8

#: Processes besides the API workers that own a connection pool in the
#: production Compose layout: the background worker and the one-shot
#: migration job (``docker-compose.prod.yml``).
DEFAULT_BACKGROUND_PROCESSES = 2

#: Defaults mirror docker-compose.prod.yml / app.database.session so the
#: guard evaluates the shipped layout when a value is left unset.
DEFAULT_API_WORKERS = 2
DEFAULT_POOL_SIZE = 2
DEFAULT_MAX_OVERFLOW = 3
DEFAULT_POSTGRES_MAX_CONNECTIONS = 60


@dataclass(frozen=True)
class ConnectionBudget:
    """Peak Postgres connection demand of one process/pool layout."""

    processes: int
    connections_per_process: int
    peak_connections: int
    postgres_max_connections: int
    allowed_connections: int

    @property
    def headroom_connections(self) -> int:
        """Allowed connections left unused at peak (negative = oversized)."""
        return self.allowed_connections - self.peak_connections

    @property
    def within_budget(self) -> bool:
        return self.peak_connections <= self.allowed_connections


def connection_budget(
    *,
    api_workers: int,
    pool_size: int,
    max_overflow: int,
    postgres_max_connections: int,
    background_processes: int = DEFAULT_BACKGROUND_PROCESSES,
    max_share: float = MAX_CONNECTION_SHARE,
) -> ConnectionBudget:
    """Peak connections = processes x (pool_size + max_overflow).

    Every API worker and background process owns its own SQLAlchemy pool, so
    demand multiplies by process count; ``max_overflow`` connections are
    opened under burst and count toward the peak.
    """
    if api_workers < 1 or background_processes < 0:
        raise ValueError("worker/process counts must be positive")
    if pool_size < 1 or max_overflow < 0:
        raise ValueError("pool_size must be >= 1 and max_overflow >= 0")
    if postgres_max_connections < 1:
        raise ValueError("postgres_max_connections must be >= 1")
    if not 0 < max_share <= 1:
        raise ValueError("max_share must be in (0, 1]")
    processes = api_workers + background_processes
    per_process = pool_size + max_overflow
    return ConnectionBudget(
        processes=processes,
        connections_per_process=per_process,
        peak_connections=processes * per_process,
        postgres_max_connections=postgres_max_connections,
        allowed_connections=math.floor(postgres_max_connections * max_share),
    )


def _env_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


def capacity_problems(env: Mapping[str, str]) -> list[str]:
    """Startup problems for an environment whose pools oversubscribe Postgres.

    Only the connection budget is enforced: it is the one capacity mistake
    that is fully determined by configuration. Rates and latencies are
    measured, not configured, so they belong in the design doc, not a boot
    gate. Unset values fall back to the shipped Compose defaults.
    """
    budget = connection_budget(
        api_workers=max(1, _env_int(env, "GUNICORN_WORKERS", DEFAULT_API_WORKERS)),
        pool_size=max(1, _env_int(env, "DB_POOL_SIZE", DEFAULT_POOL_SIZE)),
        max_overflow=_env_int(env, "DB_MAX_OVERFLOW", DEFAULT_MAX_OVERFLOW),
        postgres_max_connections=max(
            1,
            _env_int(
                env,
                "POSTGRES_MAX_CONNECTIONS",
                DEFAULT_POSTGRES_MAX_CONNECTIONS,
            ),
        ),
    )
    if budget.within_budget:
        return []
    return [
        "GUNICORN_WORKERS/DB_POOL_SIZE/DB_MAX_OVERFLOW "
        f"(peak {budget.peak_connections} Postgres connections exceeds "
        f"{budget.allowed_connections} allowed of "
        f"POSTGRES_MAX_CONNECTIONS={budget.postgres_max_connections}; "
        "raise POSTGRES_MAX_CONNECTIONS or shrink workers/pools together)"
    ]


def required_concurrency(requests_per_second: float, latency_seconds: float) -> float:
    """Little's law: in-flight requests needed to sustain a rate.

    Example: 2 AI replies/second at 10 s end-to-end latency needs 20
    requests in flight — and, for any leg that holds a database connection
    for the whole call, 20 pooled connections.
    """
    if requests_per_second < 0 or latency_seconds < 0:
        raise ValueError("rate and latency must be >= 0")
    return requests_per_second * latency_seconds


def max_requests_per_second(concurrency: float, latency_seconds: float) -> float:
    """Little's law inverted: sustainable rate for a concurrency ceiling."""
    if concurrency < 0 or latency_seconds <= 0:
        raise ValueError("concurrency must be >= 0 and latency > 0")
    return concurrency / latency_seconds


def storage_bytes(rows_per_day: float, bytes_per_row: float, days: float) -> float:
    """Linear table growth estimate (before indexes; budget ~1.5-2x total)."""
    if min(rows_per_day, bytes_per_row, days) < 0:
        raise ValueError("storage inputs must be >= 0")
    return rows_per_day * bytes_per_row * days


def embedding_bytes(chunks: int, dimensions: int) -> int:
    """Raw pgvector payload: one float32 per dimension, per chunk.

    At the default 1024 dimensions that is 4 KiB per chunk before row and
    HNSW index overhead, so 100k chunks are ~400 MiB of vector payload alone.
    """
    if chunks < 0 or dimensions < 1:
        raise ValueError("chunks must be >= 0 and dimensions >= 1")
    return chunks * dimensions * 4


def redis_bytes(
    keys: int, average_value_bytes: float, overhead_bytes: int = 90
) -> float:
    """Redis memory estimate including per-key overhead (~90 B: dict entry,
    key string, TTL metadata). Production caps Redis at 256 MB with
    ``noeviction``, so this estimate is a hard ceiling, not a cache target.
    """
    if keys < 0 or average_value_bytes < 0 or overhead_bytes < 0:
        raise ValueError("redis inputs must be >= 0")
    return keys * (average_value_bytes + overhead_bytes)
