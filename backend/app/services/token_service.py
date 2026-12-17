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


def issue_token_pair(
    *, user_id: str, email: str, name: Optional[str] = None
) -> TokenPair:
    """Mint a fresh access+refresh pair for a brand-new session (login)."""
    family_id = str(uuid.uuid4())
    pair = _issue(user_id=user_id, email=email, name=name, family_id=family_id)
    families = _cache().get(_user_families_key(user_id)) or []
    families.append(family_id)
    _cache().set(
        _user_families_key(user_id), families, ttl_seconds=_REFRESH_TTL_SECONDS()
    )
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
        access_token=access_token, refresh_token=refresh_token, expires_in=expires_in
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


def rotate(refresh_token: str) -> TokenPair:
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
    return _issue(
        user_id=record["user_id"],
        email=record["email"],
        name=record.get("name"),
        family_id=record["family_id"],
    )


def revoke(refresh_token: str) -> None:
    """Revoke a single refresh token (logout on this device)."""
    _cache().delete(_token_key(refresh_token))


def _revoke_family_id(family_id: str) -> None:
    """Delete every live and tombstoned token of one login family."""
    family = _cache().get(_family_key(family_id)) or []
    for digest in family:
        # Family lists hold digests, never raw tokens.
        _cache().delete(f"token:{digest}")
        _cache().delete(f"used:{digest}")
    _cache().delete(_family_key(family_id))


def revoke_all_for_user(user_id: str) -> None:
    """Revoke every session for a user (password reset / security event)."""
    families = _cache().get(_user_families_key(user_id)) or []
    for family_id in families:
        _revoke_family_id(family_id)
    _cache().delete(_user_families_key(user_id))
