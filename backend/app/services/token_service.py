"""TokenService — issues, rotates, and revokes access/refresh token pairs.

Design (SOLID — single responsibility, one level below AuthService):

    AuthService
        -> TokenService   (this module: JWT + refresh-token lifecycle)
        -> PasswordService (app.core.security: hash/verify)
        -> UserRepository (app.database.repositories.user_repository)

Refresh tokens are opaque random strings (not JWTs) tracked in the shared
cache (Redis when configured, in-process otherwise — see
app/services/cache.py::get_shared_cache) so they can be individually
revoked. Only the SHA-256 digest of a refresh token is ever stored (as the
cache key, in family lists, and in reuse tombstones), so a cache/Redis leak
does not hand out usable sessions; the raw token exists only in the
response that issued it. Rotation: every ``/auth/refresh`` call deletes the presented
token and issues a brand new one — if a *revoked* token is ever presented
again (replay of a stolen token after the legitimate client already
rotated), the whole family is revoked, matching OWASP's refresh-token
rotation-with-reuse-detection guidance.

Index consistency: the per-family token list and the per-user family list
are read-modify-write values, so every mutation of either list (and every
decision based on it, such as pruning a dead session) runs under a short
cache-backed lock keyed by family or user. Without that, two concurrent
logins could each overwrite the other's family entry — leaving a live
session that logout-everywhere cannot see — and a rotation racing a
revocation could append its new token after the revocation read the list,
resurrecting a session that was just killed. Locks are only ever nested
user-then-family, never the reverse, so they cannot deadlock each other.

Access-token revocation: access tokens are stateless JWTs, so revoking a
session also writes a cutoff marker (per family, and per user for
logout-everywhere). Verification rejects any access token issued at or
before the cutoff for its user or family. Markers live for the full
remaining lifetime of the longest-lived token they can reject — access
TTL plus the verification leeway plus a small buffer — so a revoked token
cannot become acceptable again in its leeway window after the marker
expires.
"""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterator, Optional

from app.core.config import settings
from app.core.security import create_access_token, generate_refresh_token
from app.services.cache import get_shared_cache

log = logging.getLogger("app.auth.tokens")

_REFRESH_TTL_SECONDS = lambda: settings.jwt_refresh_ttl_days * 86400  # noqa: E731

#: Index locks guard a handful of cache operations; the TTL only bounds how
#: long a crashed holder can block others, and the wait bounds how long a
#: caller blocks before failing closed instead of mutating an index it does
#: not hold.
_LOCK_TTL_SECONDS = 10.0
_LOCK_WAIT_SECONDS = 5.0
_LOCK_POLL_SECONDS = 0.01

#: Family lists keep the most recent token digests. The live token is
#: always the newest entry, and reuse of an older token is still caught by
#: its own tombstone (which carries the family id), so bounding the list
#: only leaves old tombstones to expire on their own TTL instead of being
#: deleted eagerly on revocation.
_MAX_FAMILY_DIGESTS = 64

#: Extra marker lifetime past access TTL + leeway, covering clock skew
#: between the node that issued a token and the node that revoked it.
_ACCESS_REVOCATION_BUFFER_SECONDS = 60


def _cache():
    return get_shared_cache("refresh")


@dataclass
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str = "Bearer"
    #: Login family (session) this pair belongs to. Internal identifier,
    #: safe to show the session owner; it is not a credential.
    family_id: str = ""


def hash_token(raw_token: str) -> str:
    """SHA-256 hex digest under which a bearer token is stored at rest.

    Shared by refresh/share/invite token storage: the raw token is returned
    to its holder once at creation and never persisted.
    """
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _token_key(refresh_token: str) -> str:
    return f"token:{hash_token(refresh_token)}"


def _family_key(family_id: str) -> str:
    return f"family:{family_id}"


def _user_families_key(user_id: str) -> str:
    return f"userfam:{user_id}"


def _family_meta_key(family_id: str) -> str:
    return f"family_meta:{family_id}"


def _used_key(refresh_token: str) -> str:
    return f"used:{hash_token(refresh_token)}"


def _user_access_cutoff_key(user_id: str) -> str:
    return f"access_revoked_before_user:{user_id}"


def _family_access_cutoff_key(family_id: str) -> str:
    return f"access_revoked_before_family:{family_id}"


@contextmanager
def _index_lock(scope: str) -> Iterator[None]:
    """Hold the cache-backed lock for one index (``user:<id>``/``family:<id>``).

    Acquisition is the atomic ``set_if_not_exists`` both cache backends
    provide; release deletes only our own owner value, so an expired lock
    that another caller has since taken is never released by us. Callers
    that cannot acquire in time fail closed with ``RuntimeError`` rather
    than mutate a shared index unlocked.
    """
    key = f"lock:{scope}"
    owner = uuid.uuid4().hex
    deadline = time.monotonic() + _LOCK_WAIT_SECONDS
    while not _cache().set_if_not_exists(key, owner, ttl_seconds=_LOCK_TTL_SECONDS):
        if time.monotonic() >= deadline:
            raise RuntimeError("token index lock unavailable")
        time.sleep(_LOCK_POLL_SECONDS)
    try:
        yield
    finally:
        try:
            _cache().delete_if_value(key, owner)
        except Exception:  # noqa: BLE001 - the lock TTL is the backstop
            log.warning("token_index_lock_release_failed scope=%s", scope)


def _user_lock(user_id: str):
    return _index_lock(f"user:{user_id}")


def _family_lock(family_id: str):
    return _index_lock(f"family:{family_id}")


# ── access-token revocation cutoffs ───────────────────────────────────────


def _access_revocation_ttl_seconds() -> float:
    """How long a cutoff marker must outlive the tokens it rejects.

    A token issued just before revocation stays acceptable until its
    ``exp`` plus the verification leeway, so the marker must cover access
    TTL + leeway (plus a skew buffer) measured from the revocation.
    Anything shorter lets the token revive once the marker expires. A
    one-day floor covers the access TTL having been configured longer
    when the token was issued than it is when it is revoked; markers are
    small and only reject tokens issued before the cutoff, so retaining
    them longer is harmless.
    """
    return max(
        settings.jwt_access_ttl_minutes * 60
        + settings.jwt_leeway_seconds
        + _ACCESS_REVOCATION_BUFFER_SECONDS,
        86400,
    )


def _set_access_cutoff(key: str) -> None:
    _cache().set(key, time.time(), ttl_seconds=_access_revocation_ttl_seconds())


def _cutoff_value(key: str) -> Optional[float]:
    value = _cache().get(key)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        # A marker we cannot read still means "revoked": fail closed.
        return float("inf")


def is_access_token_revoked(claims: dict) -> bool:
    """True when a cutoff marker rejects this access token's claims.

    Compares the precise ``issued_at`` claim minted by this service
    (falling back to the whole-second ``iat`` for tokens minted before it
    existed) against the per-user and per-family cutoffs. Tokens without
    a subject or issue time fail closed. Cache errors propagate so the
    caller can fail closed instead of accepting a possibly-revoked token.
    """
    subject = claims.get("sub")
    if not subject:
        return True
    issued_raw = claims.get("issued_at", claims.get("iat"))
    try:
        issued_at = float(issued_raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return True
    user_cutoff = _cutoff_value(_user_access_cutoff_key(str(subject)))
    if user_cutoff is not None and issued_at <= user_cutoff:
        return True
    family_id = claims.get("fam")
    if family_id:
        family_cutoff = _cutoff_value(_family_access_cutoff_key(str(family_id)))
        if family_cutoff is not None and issued_at <= family_cutoff:
            return True
    return False


# ── session metadata ──────────────────────────────────────────────────────

#: Stored user agents are truncated; the full header is never needed to let
#: a user recognise their own session.
_MAX_USER_AGENT_LENGTH = 256


def _clean_user_agent(user_agent: Optional[str]) -> Optional[str]:
    cleaned = (user_agent or "").strip()[:_MAX_USER_AGENT_LENGTH]
    return cleaned or None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record_session_meta(
    family_id: str, *, user_id: str, user_agent: Optional[str] = None
) -> None:
    """Create or refresh the display metadata for one login family.

    Only what the session list shows is stored: when the session started,
    when it last rotated, and the (truncated) user agent. No IP address and
    no token material. ``created_at`` and the original user agent survive
    refreshes; ``last_seen_at`` moves.
    """
    existing = _cache().get(_family_meta_key(family_id))
    meta = existing if isinstance(existing, dict) else {}
    now = _now_iso()
    meta.setdefault("user_id", user_id)
    meta.setdefault("created_at", now)
    if not meta.get("user_agent"):
        meta["user_agent"] = _clean_user_agent(user_agent)
    meta["last_seen_at"] = now
    _cache().set(_family_meta_key(family_id), meta, ttl_seconds=_REFRESH_TTL_SECONDS())


# ── issuing ───────────────────────────────────────────────────────────────


def issue_token_pair(
    *,
    user_id: str,
    email: str,
    name: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> TokenPair:
    """Mint a fresh access+refresh pair for a brand-new session (login)."""
    started_at = time.time()
    family_id = str(uuid.uuid4())
    pair = _issue(user_id=user_id, email=email, name=name, family_id=family_id)
    with _user_lock(user_id):
        # A logout-everywhere that landed while this login was being
        # minted must not leave the new session behind: its access token
        # is already cut off by the user marker, and its refresh token
        # would otherwise rotate into a fresh, accepted pair.
        user_cutoff = _cutoff_value(_user_access_cutoff_key(user_id))
        if user_cutoff is not None and started_at <= user_cutoff:
            _revoke_family_id(family_id)
            raise ValueError("session_revoked")
        families = _cache().get(_user_families_key(user_id)) or []
        if family_id not in families:
            families.append(family_id)
        _cache().set(
            _user_families_key(user_id), families, ttl_seconds=_REFRESH_TTL_SECONDS()
        )
    _record_session_meta(family_id, user_id=user_id, user_agent=user_agent)
    return pair


def _issue(
    *, user_id: str, email: str, name: Optional[str], family_id: str
) -> TokenPair:
    """Mint a pair inside ``family_id``; caller holds no family lock."""
    with _family_lock(family_id):
        return _issue_locked(
            user_id=user_id, email=email, name=name, family_id=family_id
        )


def _issue_locked(
    *, user_id: str, email: str, name: Optional[str], family_id: str
) -> TokenPair:
    """Mint a pair; the caller must hold the family lock.

    Refuses to issue into a family that has been revoked: the cutoff
    marker is written before the revocation deletes tokens, so a rotation
    that was in flight when its family was killed aborts here instead of
    appending a live token the revocation never saw.
    """
    if _cutoff_value(_family_access_cutoff_key(family_id)) is not None:
        raise ValueError("session_revoked")
    access_token, expires_in = create_access_token(
        sub=user_id,
        email=email,
        name=name,
        extra_claims={"fam": family_id, "issued_at": time.time()},
    )
    refresh_token = generate_refresh_token()
    _cache().set(
        _token_key(refresh_token),
        {"user_id": user_id, "email": email, "name": name, "family_id": family_id},
        ttl_seconds=_REFRESH_TTL_SECONDS(),
    )
    # Track every live token digest in its family so a reuse-detected breach
    # can revoke all of them at once, not just the one presented.
    family = _cache().get(_family_key(family_id)) or []
    digest = hash_token(refresh_token)
    if digest not in family:
        family.append(digest)
    _cache().set(
        _family_key(family_id),
        family[-_MAX_FAMILY_DIGESTS:],
        ttl_seconds=_REFRESH_TTL_SECONDS(),
    )
    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        family_id=family_id,
    )


def peek_user_id(refresh_token: str) -> Optional[str]:
    """Auth subject owning a live refresh token, without consuming it.

    Lets the auth service refuse rotation for a disabled account (and revoke
    the family) before the token is spent. ``None`` for unknown/expired
    tokens, which :func:`rotate` then rejects with its usual error.
    """
    record = _cache().get(_token_key(refresh_token))
    if isinstance(record, dict):
        user_id = record.get("user_id")
        return str(user_id) if user_id else None
    return None


def peek_family_id(refresh_token: str) -> Optional[str]:
    """Login family (session id) owning a live refresh token, if any.

    Lets the session list mark the caller's own session as ``current``
    without consuming the token. ``None`` for unknown/expired tokens.
    """
    record = _cache().get(_token_key(refresh_token))
    if isinstance(record, dict):
        family_id = record.get("family_id")
        return str(family_id) if family_id else None
    return None


def rotate(refresh_token: str, *, user_agent: Optional[str] = None) -> TokenPair:
    """Validate + rotate a refresh token. Raises ``ValueError`` if invalid/expired.

    Rotation is single-winner: the live record is taken with an atomic
    ``consume`` (Redis GETDEL / locked pop in-process), so two concurrent
    refreshes with the same token cannot both succeed. The whole rotation
    runs under the family lock, so the session list and revocations only
    ever observe the family with the old token or the new one, never in
    between. The consumed token leaves a tombstone carrying its family id.
    Presenting a tombstoned token again — when it was already spent before
    this call looked — is reuse, which revokes the whole family. A token
    that was live when this call looked but spent by a concurrent rotation
    is a lost race between legitimate clients, not reuse, and only fails
    this call.
    """
    peeked = _cache().get(_token_key(refresh_token))
    if not isinstance(peeked, dict) or not peeked.get("family_id"):
        tombstone = _cache().get(_used_key(refresh_token))
        if isinstance(tombstone, dict) and tombstone.get("family_id"):
            _revoke_family_id(str(tombstone["family_id"]))
            log.warning("refresh_reuse_detected family=%s", tombstone["family_id"])
        raise ValueError("invalid_or_reused_refresh_token")

    family_id = str(peeked["family_id"])
    with _family_lock(family_id):
        record = _cache().consume(_token_key(refresh_token))
        if not isinstance(record, dict):
            raise ValueError("invalid_or_reused_refresh_token")
        _cache().set(
            _used_key(refresh_token),
            {"family_id": record["family_id"], "user_id": record.get("user_id")},
            ttl_seconds=_REFRESH_TTL_SECONDS(),
        )
        pair = _issue_locked(
            user_id=record["user_id"],
            email=record["email"],
            name=record.get("name"),
            family_id=record["family_id"],
        )
        _record_session_meta(
            record["family_id"], user_id=record["user_id"], user_agent=user_agent
        )
        return pair


# ── revocation ────────────────────────────────────────────────────────────


def _family_has_live_token(family_id: str) -> bool:
    """True while any token digest in the family still has a live record.

    Callers deciding whether to prune the family must hold the family
    lock, or a rotation in flight can make a live session look dead.
    """
    family = _cache().get(_family_key(family_id)) or []
    return any(_cache().get(f"token:{digest}") is not None for digest in family)


def _forget_family_locked(user_id: str, family_id: str) -> None:
    """Drop a family from the user's session index; caller holds the user lock."""
    families = _cache().get(_user_families_key(user_id)) or []
    remaining = [f for f in families if f != family_id]
    if remaining:
        _cache().set(
            _user_families_key(user_id),
            remaining,
            ttl_seconds=_REFRESH_TTL_SECONDS(),
        )
    else:
        _cache().delete(_user_families_key(user_id))
    _cache().delete(_family_meta_key(family_id))


def _forget_family(user_id: str, family_id: str) -> None:
    """Drop a family from the user's session index and delete its metadata."""
    with _user_lock(user_id):
        _forget_family_locked(user_id, family_id)


def revoke(refresh_token: str) -> None:
    """Revoke the session a refresh token belongs to (logout on this device).

    The whole family is revoked, including its access tokens, so logout
    still ends the session when the presented token was already rotated
    by a concurrent refresh: the tombstone identifies the family.
    Unknown tokens are ignored; logout always succeeds for the caller.
    """
    record = _cache().get(_token_key(refresh_token))
    if isinstance(record, dict) and record.get("family_id"):
        family_id = str(record["family_id"])
        user_id = record.get("user_id")
    else:
        tombstone = _cache().get(_used_key(refresh_token))
        if not isinstance(tombstone, dict) or not tombstone.get("family_id"):
            return
        family_id = str(tombstone["family_id"])
        user_id = tombstone.get("user_id")
    _revoke_family_id(family_id)
    if user_id:
        _forget_family(str(user_id), family_id)


def _revoke_family_id(family_id: str) -> None:
    """Delete every live and tombstoned token of one login family.

    The access-token cutoff is written first, before the lock, so access
    tokens die immediately and a rotation in flight aborts when it tries
    to issue into the family; the refresh cleanup then runs under the
    family lock so it cannot miss a token appended concurrently.
    """
    _set_access_cutoff(_family_access_cutoff_key(family_id))
    with _family_lock(family_id):
        family = _cache().get(_family_key(family_id)) or []
        for digest in family:
            # Family lists hold digests, never raw tokens.
            _cache().delete(f"token:{digest}")
            _cache().delete(f"used:{digest}")
        _cache().delete(_family_key(family_id))
        _cache().delete(_family_meta_key(family_id))


def revoke_all_for_user(user_id: str) -> None:
    """Revoke every session for a user (password reset / security event).

    The per-user access cutoff is written first, so access tokens die
    immediately and a login minted concurrently aborts instead of
    surviving; the family index is then drained under the user lock so a
    concurrent login cannot append a family after the drain read it.
    """
    _set_access_cutoff(_user_access_cutoff_key(user_id))
    with _user_lock(user_id):
        families = _cache().get(_user_families_key(user_id)) or []
        for family_id in dict.fromkeys(families):
            _revoke_family_id(str(family_id))
        _cache().delete(_user_families_key(user_id))


# ── session list / per-session revoke ─────────────────────────────────────


def _parse_iso(value: object) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def list_sessions(
    user_id: str, *, current_family_id: Optional[str] = None
) -> list[dict]:
    """Live sessions for ``user_id``, newest first.

    A family counts as a session only while it still holds a live refresh
    token; dead families (logged out, expired, reuse-revoked) are pruned
    from the index as they are found. The index read, the per-family
    liveness checks (each under its family lock, so a rotation in flight
    is never mistaken for a dead session) and the prune write all run
    under the user lock, so a concurrent login cannot be overwritten by
    the prune. Sessions issued before metadata was recorded report
    ``None`` timestamps/user agent rather than invented values. Raises
    whatever the cache raises when the store is unreachable, so callers
    can answer honestly instead of showing an empty list.
    """
    sessions: list[dict] = []
    with _user_lock(user_id):
        families = _cache().get(_user_families_key(user_id)) or []
        live_families: list[str] = []
        for family_id in families:
            with _family_lock(str(family_id)):
                if not _family_has_live_token(str(family_id)):
                    _cache().delete(_family_meta_key(str(family_id)))
                    continue
                live_families.append(family_id)
                meta = _cache().get(_family_meta_key(str(family_id)))
            meta = meta if isinstance(meta, dict) else {}
            sessions.append(
                {
                    "id": family_id,
                    "created_at": _parse_iso(meta.get("created_at")),
                    "last_seen_at": _parse_iso(meta.get("last_seen_at")),
                    "user_agent": meta.get("user_agent") or None,
                    "current": family_id == current_family_id,
                }
            )
        if live_families != list(families):
            if live_families:
                _cache().set(
                    _user_families_key(user_id),
                    live_families,
                    ttl_seconds=_REFRESH_TTL_SECONDS(),
                )
            else:
                _cache().delete(_user_families_key(user_id))
    # Id as final key: sessions sharing a timestamp otherwise keep
    # index order, which depends on login race timing.
    sessions.sort(
        key=lambda s: (
            s["last_seen_at"]
            or s["created_at"]
            or datetime.min.replace(tzinfo=timezone.utc),
            s["id"],
        ),
        reverse=True,
    )
    return sessions


def revoke_session(user_id: str, family_id: str) -> bool:
    """Revoke one session of ``user_id``. False when it is not theirs.

    Ownership is checked against the user's own family index, so one user
    can never revoke (or probe) another user's session id. The check and
    the index update run under the user lock, so a concurrent login or
    prune cannot resurrect or drop the wrong entry.
    """
    with _user_lock(user_id):
        families = _cache().get(_user_families_key(user_id)) or []
        if family_id not in families:
            return False
        _revoke_family_id(family_id)
        _forget_family_locked(user_id, family_id)
        return True
