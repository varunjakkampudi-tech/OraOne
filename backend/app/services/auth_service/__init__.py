"""Self-hosted authentication service.

OraOne signs users in with a one-time code sent by email (passwordless). A
password sign-in exists only for local development, behind an explicit
environment flag, so that seeded development accounts can be used without
mail delivery. It is refused in every production-like environment.

Responsibilities:
    * email-code sign-in (request a code, verify it, issue tokens)
    * email change (code sent to the new address, then every session revoked)
    * development-only password sign-in
    * refresh-token rotation, logout, logout-all and the session list

Routes stay thin (see ``app/api/auth/routes.py``); this module holds the rules.

Implementation lives in this package's modules (common, sessions, email_code, email_change);
this package re-exports every name the former single module defined
so existing imports keep working.
"""

from __future__ import annotations

from app.core.config import settings
from app.database.repositories.user_repository import UserRepository
from app.services.cache import get_shared_cache

from app.services.auth_service.common import (
    log,
    _LOGIN_CODE_TTL_SECONDS,
    RESEND_COOLDOWN_SECONDS,
    _CODE_CACHE_NAMESPACE,
    _GUARD_CACHE_NAMESPACE,
    MAX_CODE_ATTEMPTS,
    MAX_CODE_SENDS,
    _LIMIT_WINDOW_SECONDS,
    _AUTH_UNAVAILABLE,
    _cache,
    _code_key,
    _hmac_digest,
    _hash_code,
    _hash_email_change_code,
    _consumed_digest_matches,
    _window_bucket,
    _attempt_key,
    _send_key,
    _cooldown_key,
    _guard_cache,
    _guard_store,
    _to_tokens_response,
    EmailDeliveryError,
)
from app.services.auth_service.sessions import (
    _issue_tokens,
    refresh_tokens,
    _account_is_active,
    logout,
    logout_all,
    _SESSIONS_UNAVAILABLE,
    list_sessions,
    revoke_session,
)
from app.services.auth_service.email_code import (
    request_email_code,
    _require_signup_acceptance,
    verify_email_code,
    dev_password_login,
    _dev_password_login_allowed,
)
from app.services.auth_service.email_change import (
    _EMAIL_CHANGE_UNUSABLE,
    _email_change_key,
    _email_change_attempt_key,
    _email_change_send_key,
    _email_change_cooldown_key,
    _require_active_user,
    request_email_change,
    verify_email_change,
)

__all__ = [
    "log",
    "_LOGIN_CODE_TTL_SECONDS",
    "RESEND_COOLDOWN_SECONDS",
    "_CODE_CACHE_NAMESPACE",
    "_GUARD_CACHE_NAMESPACE",
    "MAX_CODE_ATTEMPTS",
    "MAX_CODE_SENDS",
    "_LIMIT_WINDOW_SECONDS",
    "_AUTH_UNAVAILABLE",
    "_cache",
    "_code_key",
    "_hmac_digest",
    "_hash_code",
    "_hash_email_change_code",
    "_consumed_digest_matches",
    "_window_bucket",
    "_attempt_key",
    "_send_key",
    "_cooldown_key",
    "_guard_cache",
    "_guard_store",
    "_to_tokens_response",
    "EmailDeliveryError",
    "request_email_code",
    "_require_signup_acceptance",
    "verify_email_code",
    "dev_password_login",
    "_dev_password_login_allowed",
    "_issue_tokens",
    "refresh_tokens",
    "_account_is_active",
    "logout",
    "logout_all",
    "_SESSIONS_UNAVAILABLE",
    "list_sessions",
    "revoke_session",
    "_EMAIL_CHANGE_UNUSABLE",
    "_email_change_key",
    "_email_change_attempt_key",
    "_email_change_send_key",
    "_email_change_cooldown_key",
    "_require_active_user",
    "request_email_change",
    "verify_email_change",
    "settings",
    "UserRepository",
    "get_shared_cache",
]
