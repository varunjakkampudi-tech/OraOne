"""Cache backend abstraction with explicit production Redis requirements.

The entitlement snapshot cache is currently a per-process dict — correct and
fast for a single API node, but it means a mutation on node A isn't seen by
node B until each node's TTL lapses. Rather than bake that assumption in, the
storage sits behind :class:`CacheBackend` so a distributed backend (Redis +
pub/sub) can be dropped in without touching call sites.

    :class:`CacheBackend`          — the interface every backend implements.
    :class:`InProcessCacheBackend` — default; a plain dict (no cross-node sync).
    :class:`RedisCacheBackend`     — shared store with native TTL (opt-in).
    :func:`get_cache_backend`      — env-driven factory (defaults to in-process).

Selection is via ``ENTITLEMENTS_CACHE_BACKEND`` (``inprocess`` | ``redis``).
Local development may use the in-process backend. Production-like environments
must use a reachable Redis backend for shared auth, idempotency, rate-limit,
and entitlement state; silently falling back to process-local memory would
break those guarantees across workers.

``native_ttl`` tells the caller who owns expiry for *wrapped* values:
in-process backends return ``False`` (entitlements wraps values with its own
clock), distributed backends return ``True``. Independently of that flag,
both backends honour ``ttl_seconds`` passed to ``set``/``increment``/
``set_if_not_exists``: an in-process entry past its TTL is expired on read
and purged, matching Redis semantics for OTP/refresh/rate-limit keys.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from abc import ABC, abstractmethod
from typing import Any, Optional, cast

log = logging.getLogger("app.cache")


def _is_production_like() -> bool:
    """Fail closed via canonical settings (unset/unknown = production)."""
    from app.core.config import settings

    return settings.is_production


class CacheBackend(ABC):
    """A minimal key→value store used for per-org snapshot caching."""

    #: ``True`` if the backend expires keys itself (caller stores raw values);
    #: ``False`` if the caller must attach its own expiry metadata.
    native_ttl: bool = False

    #: Human-readable id for diagnostics / metrics.
    name: str = "cache"

    #: Logical namespace this instance serves (``ratelimit``, ``refresh`` …).
    #: Set by the factories; used only as a bounded-cardinality metric label,
    #: never derived from caller/tenant input.
    namespace: str = "default"

    def _record(self, operation: str, outcome: str) -> None:
        """Count one cache operation so hit rates are measurable.

        ``cache_operations_total{backend,namespace,operation,outcome}`` is
        exposed through the existing super-admin metrics snapshot. Recording
        must never break the cache operation itself, so failures are ignored.
        """
        try:
            from app.services import metrics

            metrics.inc(
                "cache_operations_total",
                backend=self.name,
                namespace=self.namespace,
                operation=operation,
                outcome=outcome,
            )
        except Exception:  # noqa: BLE001 — metrics are best-effort
            pass

    @abstractmethod
    def get(self, key: str) -> Optional[Any]: ...

    @abstractmethod
    def set(
        self, key: str, value: Any, ttl_seconds: Optional[float] = None
    ) -> None: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    def consume(self, key: str) -> Optional[Any]:
        """Return and remove a value; shared backends make this atomic."""
        value = self.get(key)
        if value is not None:
            self.delete(key)
        return value

    @abstractmethod
    def clear(self) -> None: ...

    def set_if_not_exists(
        self, key: str, value: Any, ttl_seconds: Optional[float] = None
    ) -> bool:
        """Atomically set ``key`` only if absent. Returns True if this call set it.

        Used for idempotency-key locking and refresh-token issuance. The base
        implementation is a best-effort (non-atomic) fallback; backends that
        can do better (Redis ``SET NX``) should override this.
        """
        if self.get(key) is not None:
            return False
        self.set(key, value, ttl_seconds=ttl_seconds)
        return True

    def delete_if_value(self, key: str, value: Any) -> bool:
        """Delete only if the stored value equals ``value`` (lock release)."""
        if self.get(key) != value:
            return False
        self.delete(key)
        return True

    def extend_if_value(self, key: str, value: Any, ttl_seconds: float) -> bool:
        """Refresh TTL only if the stored value equals ``value``."""
        if self.get(key) != value:
            return False
        self.set(key, value, ttl_seconds=ttl_seconds)
        return True

    def increment(self, key: str, ttl_seconds: Optional[float] = None) -> int:
        """Increment a counter, using an atomic implementation when available."""
        return self.increment_by(key, 1, ttl_seconds=ttl_seconds)

    def increment_by(
        self, key: str, amount: int, ttl_seconds: Optional[float] = None
    ) -> int:
        """Atomically add ``amount`` (may be negative, for rollback) to a counter.

        The base implementation is a best-effort fallback; the in-process
        and Redis backends override it with a locked / ``INCRBY`` version so
        concurrent reservations (for example the platform AI token cap)
        cannot overshoot by racing a read-modify-write.
        """
        value = int(self.get(key) or 0) + int(amount)
        self.set(key, value, ttl_seconds=ttl_seconds)
        return value


class InProcessCacheBackend(CacheBackend):
    """A plain in-memory dict. Single-node only — no cross-process visibility.

    ``ttl_seconds`` is honoured exactly like Redis ``EX``: entries expire on
    read (and are purged opportunistically on writes), so OTP, refresh-token
    and rate-limit keys never outlive their TTL in the fallback backend.
    ``native_ttl`` stays ``False`` only because the entitlements caller wraps
    its snapshots with its own expiry timestamp; that wrapping is unaffected.
    """

    native_ttl = False
    name = "inprocess"

    def __init__(self) -> None:
        # key -> (value, expires_at_monotonic | None)
        self._store: dict[str, tuple[Any, Optional[float]]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _expiry(ttl_seconds: Optional[float]) -> Optional[float]:
        if ttl_seconds is None or ttl_seconds <= 0:
            return None
        return time.monotonic() + ttl_seconds

    def _purge_expired_locked(self, now: float) -> None:
        expired = [
            key
            for key, (_value, expires_at) in self._store.items()
            if expires_at is not None and now >= expires_at
        ]
        for key in expired:
            del self._store[key]

    def _get_locked(self, key: str) -> Optional[Any]:
        entry = self._store.get(key)
        if entry is None:
            return None
        value, expires_at = entry
        if expires_at is not None and time.monotonic() >= expires_at:
            del self._store[key]
            return None
        return value

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            value = self._get_locked(key)
        self._record("get", "hit" if value is not None else "miss")
        return value

    def set(self, key: str, value: Any, ttl_seconds: Optional[float] = None) -> None:
        with self._lock:
            self._purge_expired_locked(time.monotonic())
            self._store[key] = (value, self._expiry(ttl_seconds))
        self._record("set", "ok")

    def consume(self, key: str) -> Optional[Any]:
        """Atomically return and remove a value (single winner under threads)."""
        with self._lock:
            value = self._get_locked(key)
            self._store.pop(key, None)
            return value

    def set_if_not_exists(
        self, key: str, value: Any, ttl_seconds: Optional[float] = None
    ) -> bool:
        with self._lock:
            if self._get_locked(key) is not None:
                return False
            self._store[key] = (value, self._expiry(ttl_seconds))
            return True

    def increment_by(
        self, key: str, amount: int, ttl_seconds: Optional[float] = None
    ) -> int:
        with self._lock:
            existing = self._store.get(key)
            current = self._get_locked(key)
            value = int(current or 0) + int(amount)
            # Like Redis INCRBY + EXPIRE-on-first-write: keep the original
            # expiry for an existing counter instead of extending the window.
            if current is not None and existing is not None:
                expires_at = existing[1]
            else:
                expires_at = self._expiry(ttl_seconds)
            self._store[key] = (value, expires_at)
        self._record("increment", "ok")
        return value

    def delete_if_value(self, key: str, value: Any) -> bool:
        with self._lock:
            if self._get_locked(key) != value:
                return False
            self._store.pop(key, None)
            return True

    def extend_if_value(self, key: str, value: Any, ttl_seconds: float) -> bool:
        with self._lock:
            if self._get_locked(key) != value:
                return False
            self._store[key] = (value, self._expiry(ttl_seconds))
            return True

    def delete(self, key: str) -> None:
        with self._lock:
            existed = self._store.pop(key, None) is not None
        self._record("delete", "hit" if existed else "miss")

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


class RedisCacheBackend(CacheBackend):
    """A shared, TTL-native cache for multi-node deployments.

    Not enabled by default. When selected it lazily imports ``redis`` and
    stores JSON-serialised snapshots under a namespaced key with a native
    ``EX`` TTL, so every API node reads the same value and expiry is handled
    by Redis. A companion pub/sub channel (see :meth:`publish_invalidation`)
    is the seam for cross-node cache invalidation — wire it to the entitlement
    mutation paths when this backend goes live.
    """

    native_ttl = True
    name = "redis"

    def __init__(self, url: str, *, prefix: str = "oraone:ent:") -> None:
        try:
            import redis
        except Exception as e:  # pragma: no cover — optional dependency
            raise RuntimeError(
                "RedisCacheBackend requires the 'redis' package. "
                "Install it and set REDIS_URL to enable the distributed cache."
            ) from e
        self._redis = redis.Redis.from_url(
            url, decode_responses=True, socket_connect_timeout=2, socket_timeout=5
        )
        # ``Redis.from_url`` is lazy. Verify reachability here so production
        # cannot boot with a cache object that will fail only on first use.
        self._redis.ping()
        self._prefix = prefix
        self._channel = f"{prefix}invalidate"

    def _k(self, key: str) -> str:
        return f"{self._prefix}{key}"

    def get(self, key: str) -> Optional[Any]:  # pragma: no cover — needs redis
        try:
            raw = cast("str | None", self._redis.get(self._k(key)))
        except Exception:
            self._record("get", "error")
            raise
        self._record("get", "hit" if raw is not None else "miss")
        return json.loads(raw) if raw is not None else None

    def set(
        self, key: str, value: Any, ttl_seconds: Optional[float] = None
    ) -> None:  # pragma: no cover
        payload = json.dumps(value, default=str)
        try:
            if ttl_seconds and ttl_seconds > 0:
                self._redis.set(self._k(key), payload, ex=int(ttl_seconds))
            else:
                self._redis.set(self._k(key), payload)
        except Exception:
            self._record("set", "error")
            raise
        self._record("set", "ok")

    def delete(self, key: str) -> None:  # pragma: no cover — needs redis
        try:
            removed = int(cast(int, self._redis.delete(self._k(key))))
        except Exception:
            self._record("delete", "error")
            raise
        self._record("delete", "hit" if removed else "miss")

    def consume(self, key: str) -> Optional[Any]:  # pragma: no cover
        raw = cast("str | None", self._redis.getdel(self._k(key)))
        return json.loads(raw) if raw is not None else None

    def clear(self) -> None:  # pragma: no cover — needs redis
        for k in self._redis.scan_iter(f"{self._prefix}*"):
            self._redis.delete(k)

    def set_if_not_exists(
        self, key: str, value: Any, ttl_seconds: Optional[float] = None
    ) -> bool:  # pragma: no cover
        payload = json.dumps(value, default=str)
        return bool(
            self._redis.set(
                self._k(key),
                payload,
                nx=True,
                ex=int(ttl_seconds) if ttl_seconds else None,
            )
        )

    def increment_by(
        self, key: str, amount: int, ttl_seconds: Optional[float] = None
    ) -> int:  # pragma: no cover
        # INCRBY is atomic in Redis; the expiry is set only when this call
        # created the counter (result == amount), matching the in-process
        # fixed-window semantics. A rollback (negative amount) on an
        # existing counter therefore never extends its window.
        try:
            value = int(cast(int, self._redis.incrby(self._k(key), int(amount))))
            if value == int(amount) and ttl_seconds:
                self._redis.expire(self._k(key), int(ttl_seconds))
        except Exception:
            self._record("increment", "error")
            raise
        self._record("increment", "ok")
        return value

    def delete_if_value(self, key: str, value: Any) -> bool:  # pragma: no cover
        script = (
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
            "return redis.call('del', KEYS[1]) else return 0 end"
        )
        return bool(
            self._redis.eval(script, 1, self._k(key), json.dumps(value, default=str))
        )

    def extend_if_value(  # pragma: no cover
        self, key: str, value: Any, ttl_seconds: float
    ) -> bool:
        script = (
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
            "return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end"
        )
        return bool(
            self._redis.eval(
                script,
                1,
                self._k(key),
                json.dumps(value, default=str),
                str(int(ttl_seconds)),
            )
        )

    def publish_invalidation(self, key: str) -> None:  # pragma: no cover — needs redis
        """Broadcast an invalidation so peer nodes drop their local copy."""
        self._redis.publish(self._channel, key)


def get_cache_backend() -> CacheBackend:
    """Build the configured cache backend (defaults to in-process locally).

    ``ENTITLEMENTS_CACHE_BACKEND=redis`` opts into :class:`RedisCacheBackend`
    using ``REDIS_URL``. Production-like environments fail closed when Redis is
    selected but missing or unreachable.
    """
    choice = os.getenv("ENTITLEMENTS_CACHE_BACKEND", "inprocess").strip().lower()
    if choice in {"redis", "distributed"}:
        url = os.getenv("REDIS_URL", "").strip()
        if not url:
            message = "ENTITLEMENTS_CACHE_BACKEND=redis requires REDIS_URL."
            if _is_production_like():
                raise RuntimeError(message)
            log.warning(
                "%s Falling back to in-process cache for local development.",
                message,
            )
            backend: CacheBackend = InProcessCacheBackend()
            backend.namespace = "entitlements"
            return backend
        try:
            backend = RedisCacheBackend(url)
            backend.namespace = "entitlements"
            # Never log the Redis URL: it may embed a password.
            log.info("entitlement cache backend: redis")
            return backend
        except Exception as e:  # pragma: no cover — optional dependency
            if _is_production_like():
                raise RuntimeError(
                    "Configured Redis entitlement cache is unavailable."
                ) from e
            # Exception text can embed the Redis URL (with password); log
            # only the type.
            log.warning(
                "Redis cache backend unavailable (%s); falling back to in-process "
                "for local development.",
                type(e).__name__,
            )
            backend = InProcessCacheBackend()
            backend.namespace = "entitlements"
            return backend
    backend = InProcessCacheBackend()
    backend.namespace = "entitlements"
    return backend


_namespaced_singletons: dict[str, CacheBackend] = {}


def get_shared_cache(namespace: str) -> CacheBackend:
    """A general-purpose namespaced cache for auth/idempotency/rate-limiting.

    Unlike :func:`get_cache_backend` (gated by
    ``ENTITLEMENTS_CACHE_BACKEND``), this always prefers Redis when
    ``REDIS_URL`` is set — refresh tokens, idempotency keys, and rate-limit
    counters all need to be shared across every worker process/node. Local
    development may fall back to process-local memory; production-like
    environments raise instead.

    One backend instance is cached per ``namespace`` for the process lifetime.
    """
    if namespace in _namespaced_singletons:
        return _namespaced_singletons[namespace]

    url = os.getenv("REDIS_URL", "").strip()
    backend: CacheBackend
    if url:
        try:
            backend = RedisCacheBackend(url, prefix=f"oraone:{namespace}:")
            log.info("shared cache [%s]: redis", namespace)
        except Exception as e:  # pragma: no cover — optional dependency
            if _is_production_like():
                raise RuntimeError(
                    f"Configured shared Redis cache is unavailable for namespace "
                    f"'{namespace}'."
                ) from e
            log.warning(
                "Redis unavailable for shared cache [%s] (%s); using in-process "
                "for local development.",
                namespace,
                type(e).__name__,
            )
            backend = InProcessCacheBackend()
    else:
        if _is_production_like():
            raise RuntimeError(
                "Shared Redis cache is required in production-like environments "
                f"for namespace '{namespace}'. Set REDIS_URL."
            )
        backend = InProcessCacheBackend()
    backend.namespace = namespace
    _namespaced_singletons[namespace] = backend
    return backend
