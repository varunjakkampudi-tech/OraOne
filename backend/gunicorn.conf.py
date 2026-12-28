"""Gunicorn configuration — process supervision for the FastAPI app.

Replaces bare `uvicorn --workers N` with Gunicorn managing a pool of
Uvicorn worker processes: automatic worker restarts on crash, graceful
reloads, and a single place to tune concurrency/timeouts for production.
Docker still owns the container lifecycle (restart policy, health checks);
Gunicorn owns process-level supervision inside the container.

Worker sizing is pinned to the container, not the host. Production Compose
limits the backend to ``BACKEND_CPU_LIMIT`` (default 1.0 CPU) and
``BACKEND_MEMORY_LIMIT`` (default 1G) and sets ``GUNICORN_WORKERS=2`` to
match (see docker-compose.prod.yml and .env.production.example). When
``GUNICORN_WORKERS`` is unset or empty, the default below derives from the
cgroup CPU quota and memory limit the kernel actually enforces — never
from the host's core count, which on a shared VM would spawn far more
workers (and database pools: each worker owns DB_POOL_SIZE +
DB_MAX_OVERFLOW connections) than the container can feed.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
worker_class = "uvicorn.workers.UvicornWorker"

# Hard ceiling whatever the host or an operator typo says: past this the
# database pool multiplication (workers x (pool_size + max_overflow), see
# app/database/session.py) threatens Postgres max_connections.
_MAX_WORKERS = 32
# Budget per Uvicorn worker when deriving from the memory limit, plus a
# reserve for the Gunicorn master and page cache. A worker that grows past
# this is recycled by max_requests; the budget only sizes the pool.
_WORKER_MEMORY_BUDGET_BYTES = 256 * 1024 * 1024
_MASTER_MEMORY_RESERVE_BYTES = 256 * 1024 * 1024


def _read_int(path: str) -> int | None:
    try:
        return int(Path(path).read_text().strip())
    except (OSError, ValueError):
        return None


def _effective_cpus(
    cpu_max_path: str = "/sys/fs/cgroup/cpu.max",
    quota_path: str = "/sys/fs/cgroup/cpu/cpu.cfs_quota_us",
    period_path: str = "/sys/fs/cgroup/cpu/cpu.cfs_period_us",
) -> float:
    """CPUs this process may actually use: cgroup quota, else affinity."""
    try:
        quota_raw, _, period_raw = Path(cpu_max_path).read_text().strip().partition(" ")
        if quota_raw and quota_raw != "max":
            period = int(period_raw) if period_raw else 100_000
            if period > 0:
                return max(0.1, int(quota_raw) / period)
    except (OSError, ValueError):
        pass
    quota = _read_int(quota_path)
    period_us = _read_int(period_path)
    if quota is not None and quota > 0 and period_us:
        return max(0.1, quota / period_us)
    try:
        return float(len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        return float(os.cpu_count() or 1)


def _memory_capped_workers(
    memory_max_path: str = "/sys/fs/cgroup/memory.max",
    memory_limit_path: str = "/sys/fs/cgroup/memory/memory.limit_in_bytes",
) -> int | None:
    """Worker ceiling from the cgroup memory limit, or None if unlimited."""
    limit = _read_int(memory_max_path)
    if limit is None:
        limit = _read_int(memory_limit_path)
    # cgroup v1 reports a near-2^63 sentinel when unlimited.
    if limit is None or limit <= 0 or limit > 1 << 62:
        return None
    usable = limit - _MASTER_MEMORY_RESERVE_BYTES
    return max(1, usable // _WORKER_MEMORY_BUDGET_BYTES)


def _default_workers() -> int:
    """Two async workers per effective CPU (they wait on AI/DB I/O), capped
    by the memory limit and the hard ceiling. The Compose default of
    1.0 CPU / 1G therefore yields 2 workers."""
    by_cpu = max(1, math.ceil(_effective_cpus() * 2))
    by_memory = _memory_capped_workers()
    sized = by_cpu if by_memory is None else min(by_cpu, by_memory)
    return min(sized, _MAX_WORKERS)


def _int_setting(name: str, default: int, *, minimum: int = 1) -> int:
    """Parse an integer setting; empty/invalid values fall back, never crash.

    The env templates ship these keys empty (``GUNICORN_WORKERS=``), so an
    empty value must mean "use the default", not a boot failure.
    """
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= minimum else default


workers = min(_int_setting("GUNICORN_WORKERS", _default_workers()), _MAX_WORKERS)

# Restart a worker if it doesn't finish a request within this many seconds —
# prevents one hung request (e.g. a stuck upstream AI call) from wedging a
# worker forever. Generous because document processing/AI calls are slow.
timeout = _int_setting("GUNICORN_TIMEOUT_SECONDS", 120)

# Recycle workers periodically to bound the impact of any slow memory leak
# (jitter avoids every worker restarting at the same instant).
max_requests = _int_setting("GUNICORN_MAX_REQUESTS", 2000)
max_requests_jitter = _int_setting("GUNICORN_MAX_REQUESTS_JITTER", 200, minimum=0)

graceful_timeout = _int_setting("GUNICORN_GRACEFUL_TIMEOUT_SECONDS", 30)
keepalive = _int_setting("GUNICORN_KEEPALIVE_SECONDS", 5)

# Gunicorn's access log writes the raw request line, which includes
# path-borne credentials (Telegram bot token, share tokens). Disabled by
# default; the app's structured access log records route templates only.
accesslog = "-" if os.environ.get("GUNICORN_RAW_ACCESS_LOG") == "1" else None
errorlog = "-"  # stderr
loglevel = os.environ.get("GUNICORN_LOG_LEVEL", "").strip() or "info"
