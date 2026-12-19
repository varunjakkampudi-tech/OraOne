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
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from app.core.config import settings
from app.core.security import create_access_token, generate_refresh_token
from app.services.cache import get_shared_cache

log = logging.getLogger("app.auth.tokens")

_REFRESH_TTL_SECONDS = lambda: settings.jwt_refresh_ttl_days * 86400  # noqa: E731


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


def issue_token_pair(
    *,
    user_id: str,
    email: str,
    name: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> TokenPair:
    """Mint a fresh access+refresh pair for a brand-new session (login)."""
    family_id = str(uuid.uuid4())
    pair = _issue(user_id=user_id, email=email, name=name, family_id=family_id)
    families = _cache().get(_user_families_key(user_id)) or []
    families.append(family_id)
    _cache().set(
        _user_families_key(user_id), families, ttl_seconds=_REFRESH_TTL_SECONDS()
    )
    _record_session_meta(family_id, user_id=user_id, user_agent=user_agent)
    return pair


def _issue(
    *, user_id: str, email: str, name: Optional[str], family_id: str
) -> TokenPair:
    access_token, expires_in = create_access_token(sub=user_id, email=email, name=name)
    refresh_token = generate_refresh_token()
    _cache().set(
        _token_key(refresh_token),
        {"user_id": user_id, "email": email, "name": name, "family_id": family_id},
        ttl_seconds=_REFRESH_TTL_SECONDS(),
    )
    # Track every live token digest in its family so a reuse-detected breach
    # can revoke all of them at once, not just the one presented.
    family = _cache().get(_family_key(family_id)) or []
    family.append(hash_token(refresh_token))
    _cache().set(_family_key(family_id), family, ttl_seconds=_REFRESH_TTL_SECONDS())
    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        family_id=family_id,
    )


def _used_key(refresh_token: str) -> str:
    return f"used:{hash_token(refresh_token)}"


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
    refreshes with the same token cannot both succeed. The consumed token
    leaves a tombstone carrying its family id. Presenting a tombstoned token
    again is reuse, which revokes the whole family.
    """
    record = _cache().consume(_token_key(refresh_token))
    if record is None:
        tombstone = _cache().get(_used_key(refresh_token))
        if isinstance(tombstone, dict) and tombstone.get("family_id"):
            _revoke_family_id(tombstone["family_id"])
            log.warning("refresh_reuse_detected family=%s", tombstone["family_id"])
        raise ValueError("invalid_or_reused_refresh_token")

    _cache().set(
        _used_key(refresh_token),
        {"family_id": record["family_id"]},
        ttl_seconds=_REFRESH_TTL_SECONDS(),
    )
    pair = _issue(
        user_id=record["user_id"],
        email=record["email"],
        name=record.get("name"),
        family_id=record["family_id"],
    )
    _record_session_meta(
        record["family_id"], user_id=record["user_id"], user_agent=user_agent
    )
    return pair


def _family_has_live_token(family_id: str) -> bool:
    """True while any token digest in the family still has a live record."""
    family = _cache().get(_family_key(family_id)) or []
    return any(_cache().get(f"token:{digest}") is not None for digest in family)


def _forget_family(user_id: str, family_id: str) -> None:
    """Drop a family from the user's session index and delete its metadata."""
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


def revoke(refresh_token: str) -> None:
    """Revoke a single refresh token (logout on this device)."""
    record = _cache().get(_token_key(refresh_token))
    _cache().delete(_token_key(refresh_token))
    # When that was the family's last live token the session is over: drop
    # it from the owner's session list instead of leaving a dead entry.
    if isinstance(record, dict) and record.get("family_id") and record.get("user_id"):
        family_id = str(record["family_id"])
        if not _family_has_live_token(family_id):
            _forget_family(str(record["user_id"]), family_id)


def _revoke_family_id(family_id: str) -> None:
    """Delete every live and tombstoned token of one login family."""
    family = _cache().get(_family_key(family_id)) or []
    for digest in family:
        # Family lists hold digests, never raw tokens.
        _cache().delete(f"token:{digest}")
        _cache().delete(f"used:{digest}")
    _cache().delete(_family_key(family_id))
    _cache().delete(_family_meta_key(family_id))


def revoke_all_for_user(user_id: str) -> None:
    """Revoke every session for a user (password reset / security event)."""
    families = _cache().get(_user_families_key(user_id)) or []
    for family_id in families:
        _revoke_family_id(family_id)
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
    from the index as they are found. Sessions issued before metadata was
    recorded report ``None`` timestamps/user agent rather than invented
    values. Raises whatever the cache raises when the store is unreachable,
    so callers can answer honestly instead of showing an empty list.
    """
    families = _cache().get(_user_families_key(user_id)) or []
    sessions: list[dict] = []
    live_families: list[str] = []
    for family_id in families:
        if not _family_has_live_token(family_id):
            _cache().delete(_family_meta_key(family_id))
            continue
        live_families.append(family_id)
        meta = _cache().get(_family_meta_key(family_id))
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
    sessions.sort(
        key=lambda s: (
            s["last_seen_at"]
            or s["created_at"]
            or datetime.min.replace(tzinfo=timezone.utc)
        ),
        reverse=True,
    )
    return sessions


def revoke_session(user_id: str, family_id: str) -> bool:
    """Revoke one session of ``user_id``. False when it is not theirs.

    Ownership is checked against the user's own family index, so one user
    can never revoke (or probe) another user's session id.
    """
    families = _cache().get(_user_families_key(user_id)) or []
    if family_id not in families:
        return False
    _revoke_family_id(family_id)
    _forget_family(user_id, family_id)
    return True
