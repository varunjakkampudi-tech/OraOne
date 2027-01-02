"""Redis-backed idempotency middleware.

Mutating requests (POST/PUT/PATCH; DELETE is naturally idempotent and is
not cached) that carry an ``Idempotency-Key``
header are de-duplicated: the first execution's response is cached; any
retry with the same key (same principal, method and path) replays the cached
response instead of re-running the operation. Reusing a key for a different
request body is refused with 422 instead of replaying the wrong response.
Protects against duplicate agent
creation, double document uploads, etc. on client retries / network blips.

Flow:
    request (+ Idempotency-Key)
        -> cache lookup
        -> hit?  replay cached (status, body, content-type)
        -> miss? acquire short lock -> run -> cache response -> return

Responses are scoped to the calling principal: the verified user (JWT
``sub``), otherwise a digest of the presented credential, otherwise the client
IP for anonymous callers. A cached response is therefore never replayed to a
different principal. ``/api/auth/*`` is never cached, since those responses
set session cookies and carry one-time tokens.

Backed by app.services.cache.get_shared_cache("idempotency") (Redis when
REDIS_URL is set, in-process otherwise). Never blocks requests that don't
send the header — this is strictly opt-in per the API contract.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets

from app.core.log_redaction import route_label

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.services.cache import get_shared_cache

log = logging.getLogger("app.idempotency")

_HEADER = "Idempotency-Key"
#: Keys become part of Redis key names held for 24 h; bound them so a caller
#: cannot mint unbounded-size keys against the 256 MB noeviction Redis.
#: 255 printable ASCII characters (no spaces) covers UUIDs and ULIDs with
#: room to spare and matches common provider limits.
_MAX_KEY_LENGTH = 255
_RESPONSE_TTL_SECONDS = 24 * 3600
_LOCK_TTL_SECONDS = 30
_METHODS = {"POST", "PUT", "PATCH"}


def _cache():
    return get_shared_cache("idempotency")


_NEVER_CACHED_PREFIX = "/api/auth"


def _principal(request: Request) -> str:
    """Identify the caller for scoping. Never trusts an unverified subject."""
    from app.core.cookies import ACCESS_COOKIE_NAME

    auth = request.headers.get("authorization", "")
    token = (
        auth[7:].strip()
        if auth.lower().startswith("bearer ")
        else request.cookies.get(ACCESS_COOKIE_NAME, "")
    )
    api_key = request.headers.get("x-api-key", "").strip()
    if api_key:
        return "cred:" + hashlib.sha256(api_key.encode()).hexdigest()
    if token:
        try:
            from app.core.security import decode_access_token

            sub = decode_access_token(token).get("sub")
            if sub:
                return f"user:{sub}"
        except Exception:  # noqa: BLE001 - not a valid local access token
            pass
        # API keys and other credentials: digest of the full credential.
        return "cred:" + hashlib.sha256(token.encode()).hexdigest()
    from app.middleware.rate_limit import _client_ip

    return f"anon:{_client_ip(request)}"


def _scope_key(request: Request, idem_key: str) -> str:
    # Namespaced by method + path + verified principal + project context so
    # the same key from two users, operations or projects can never collide
    # (project-scoped creates select their tenant via X-Project-Id).
    project = request.headers.get("x-project-id", "").strip()
    return (
        f"{request.method}:{request.url.path}:{_principal(request)}"
        f":project:{project}:{idem_key}"
    )


_SECRET_FIELD_MARKERS = ("api_key", "secret", "token", "password", "private_key")


def _contains_secret(value: object) -> bool:
    """True if a response body carries a one-time credential field."""
    if isinstance(value, dict):
        return any(
            any(marker in str(key).lower() for marker in _SECRET_FIELD_MARKERS)
            or _contains_secret(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_secret(item) for item in value)
    return False


async def _request_fingerprint(request: Request) -> str:
    """SHA-256 over method, path, query and the exact request body.

    A request with neither Content-Length nor Transfer-Encoding has no body
    by definition, so it is hashed as empty without touching the stream.
    """
    if "content-length" in request.headers or "transfer-encoding" in request.headers:
        body = await request.body()
    else:
        body = b""
    digest = hashlib.sha256()
    digest.update(request.method.encode())
    digest.update(b"\n")
    digest.update(request.url.path.encode())
    digest.update(b"?")
    digest.update(request.url.query.encode())
    digest.update(b"\n")
    digest.update(body)
    return digest.hexdigest()


async def idempotency_middleware(request: Request, call_next):
    if request.method not in _METHODS:
        return await call_next(request)

    path = request.url.path
    if path == _NEVER_CACHED_PREFIX or path.startswith(_NEVER_CACHED_PREFIX + "/"):
        return await call_next(request)

    idem_key = request.headers.get(_HEADER)
    if not idem_key:
        return await call_next(request)
    if len(idem_key) > _MAX_KEY_LENGTH or not all(
        33 <= ord(char) <= 126 for char in idem_key
    ):
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "error": {
                    "code": "IDEMPOTENCY_KEY_INVALID",
                    "message": (
                        "Idempotency-Key must be at most 255 printable "
                        "ASCII characters without spaces."
                    ),
                },
            },
        )

    cache = _cache()
    scoped_key = _scope_key(request, idem_key)
    fingerprint = await _request_fingerprint(request)

    # Fail CLOSED, not open: a caller that explicitly asked for idempotency
    # protection on a mutation would rather get a clear, retryable 503 than
    # silently lose that protection and risk a duplicate charge/agent/
    # document during a Redis outage.
    try:
        cached = cache.get(f"resp:{scoped_key}")
    except Exception as e:  # noqa: BLE001
        log.error(
            "idempotency_cache_unavailable path=%s err=%s",
            route_label(request),
            type(e).__name__,
        )
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "error": {
                    "code": "IDEMPOTENCY_UNAVAILABLE",
                    "message": "Idempotency protection is temporarily unavailable. Please retry shortly.",
                },
            },
            headers={"Retry-After": "5"},
        )

    if cached is not None:
        # Entries cached before fingerprints existed have none; replay those
        # (they expire within a day) rather than break an in-flight retry.
        cached_fingerprint = cached.get("fingerprint")
        if cached_fingerprint is not None and cached_fingerprint != fingerprint:
            return JSONResponse(
                status_code=422,
                content={
                    "success": False,
                    "error": {
                        "code": "IDEMPOTENCY_KEY_REUSED",
                        "message": (
                            "This Idempotency-Key was already used for a different "
                            "request. Use a new key for a different request body."
                        ),
                    },
                },
            )
        return JSONResponse(
            status_code=cached["status_code"],
            content=cached["body"],
            headers={"Idempotency-Replayed": "true"},
        )

    try:
        lock_owner = secrets.token_hex(16)
        acquired = cache.set_if_not_exists(
            f"lock:{scoped_key}", lock_owner, ttl_seconds=_LOCK_TTL_SECONDS
        )
    except Exception as e:  # noqa: BLE001
        log.error(
            "idempotency_cache_unavailable path=%s err=%s",
            route_label(request),
            type(e).__name__,
        )
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "error": {
                    "code": "IDEMPOTENCY_UNAVAILABLE",
                    "message": "Idempotency protection is temporarily unavailable. Please retry shortly.",
                },
            },
            headers={"Retry-After": "5"},
        )
    if not acquired:
        return JSONResponse(
            status_code=409,
            content={
                "success": False,
                "error": {
                    "code": "IDEMPOTENCY_IN_PROGRESS",
                    "message": "A request with this Idempotency-Key is already being processed.",
                },
            },
        )
    lock_key = f"lock:{scoped_key}"

    async def _heartbeat() -> None:
        # Keep the lock alive for slow mutations (AI/upload/crawl) so a
        # duplicate cannot start after the initial TTL; only the owner
        # token can extend or release it.
        while True:
            await asyncio.sleep(_LOCK_TTL_SECONDS / 3)
            try:
                if not cache.extend_if_value(lock_key, lock_owner, _LOCK_TTL_SECONDS):
                    return
            except Exception:  # noqa: BLE001 — best effort; lock still expires
                return

    heartbeat = asyncio.create_task(_heartbeat())
    try:
        response = await call_next(request)
        body = b"".join([chunk async for chunk in response.body_iterator])

        # Only cache successful outcomes. Auth/quota/rate-limit/conflict
        # failures are transient: replaying them for 24h would block the
        # very retry the key exists for. Credential-bearing bodies (one-time
        # API-key/webhook secrets) are never persisted in the cache.
        if 200 <= response.status_code < 300:
            try:
                parsed = json.loads(body) if body else None
            except ValueError:
                parsed = None
            if parsed is not None and not _contains_secret(parsed):
                try:
                    cache.set(
                        f"resp:{scoped_key}",
                        {
                            "status_code": response.status_code,
                            "body": parsed,
                            "fingerprint": fingerprint,
                        },
                        ttl_seconds=_RESPONSE_TTL_SECONDS,
                    )
                except Exception as e:  # noqa: BLE001 — mutation already succeeded; don't fail the response over a cache write
                    log.warning(
                        "idempotency_cache_write_failed path=%s err=%s",
                        route_label(request),
                        e,
                    )

        return Response(
            content=body,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type,
        )
    finally:
        heartbeat.cancel()
        try:
            cache.delete_if_value(lock_key, lock_owner)
        except Exception as e:  # noqa: BLE001 — lock will still expire via its own TTL
            log.warning(
                "idempotency_lock_release_failed path=%s err=%s",
                route_label(request),
                e,
            )
