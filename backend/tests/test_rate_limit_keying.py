"""Rate-limit bucket keying and the dedicated email-change tier.

Authenticated callers are bucketed per verified user whether the access
token arrives as a bearer header or in the session cookie; anonymous and
unverified callers share the client-IP bucket and cannot rotate out of it
with fabricated credentials or forwarded headers. The email-change
endpoints carry their own strict, fail-closed tier.
"""

from __future__ import annotations

from types import SimpleNamespace

import jwt
import pytest
from starlette.requests import Request
from starlette.responses import Response

from app.core.cookies import ACCESS_COOKIE_NAME
from app.core.security import create_access_token
from app.middleware import rate_limit

SHARED_IP = "203.0.113.10"


@pytest.fixture(autouse=True)
def frozen_window(monkeypatch):
    """Fixed-window buckets roll over on the window; freeze the clock."""
    monkeypatch.setattr(
        rate_limit, "time", SimpleNamespace(time=lambda: 1_700_000_000.0)
    )
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)


class FakeCache:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def increment(self, key: str, ttl_seconds=None) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]


def make_request(
    path: str = "/api/agents",
    method: str = "GET",
    ip: str = SHARED_IP,
    headers: list[tuple[bytes, bytes]] | None = None,
) -> Request:
    return Request(
        {
            "type": "http",
            "method": method,
            "path": path,
            "query_string": b"",
            "headers": headers or [],
            "client": (ip, 40000),
            "scheme": "https",
            "server": ("test", 443),
        }
    )


def bearer(token: str) -> list[tuple[bytes, bytes]]:
    return [(b"authorization", f"Bearer {token}".encode())]


def cookie(token: str) -> list[tuple[bytes, bytes]]:
    return [(b"cookie", f"{ACCESS_COOKIE_NAME}={token}".encode())]


def access_token(sub: str) -> str:
    token, _ = create_access_token(sub=sub, email=f"{sub}@example.com")
    return token


def forged_token(sub: str) -> str:
    return jwt.encode(
        {"sub": sub},
        "untrusted-signing-key-that-is-long-enough",
        algorithm="HS256",
    )


# ── Per-user buckets: bearer and cookie carriers ─────────────────────────


def test_cookie_session_gets_per_user_bucket_not_shared_ip():
    request = make_request(headers=cookie(access_token("cookie-user")))
    assert rate_limit._caller_id(request) == "user:cookie-user"


def test_two_cookie_users_behind_one_ip_do_not_share_a_bucket():
    first = make_request(headers=cookie(access_token("user-one")))
    second = make_request(headers=cookie(access_token("user-two")))
    assert rate_limit._caller_id(first) == "user:user-one"
    assert rate_limit._caller_id(second) == "user:user-two"


def test_bearer_header_wins_over_cookie_like_the_auth_dependency():
    headers = bearer(access_token("header-user")) + cookie(access_token("cookie-user"))
    assert rate_limit._caller_id(make_request(headers=headers)) == "user:header-user"


def test_invalid_bearer_does_not_fall_back_to_cookie():
    # The auth dependency rejects a present-but-invalid Authorization header
    # without consulting the cookie, so the bucket must stay IP-scoped too.
    headers = bearer(forged_token("attacker-chosen")) + cookie(
        access_token("cookie-user")
    )
    assert rate_limit._caller_id(make_request(headers=headers)) == f"ip:{SHARED_IP}"


def test_forged_cookie_subject_cannot_change_bucket():
    request = make_request(headers=cookie(forged_token("attacker-chosen")))
    assert rate_limit._caller_id(request) == f"ip:{SHARED_IP}"


def test_rotating_fabricated_credentials_stays_in_the_ip_bucket():
    for index in range(3):
        bearer_request = make_request(headers=bearer(forged_token(f"fake-{index}")))
        cookie_request = make_request(headers=cookie(forged_token(f"fake-{index}")))
        assert rate_limit._caller_id(bearer_request) == f"ip:{SHARED_IP}"
        assert rate_limit._caller_id(cookie_request) == f"ip:{SHARED_IP}"


def test_anonymous_caller_is_keyed_by_ip():
    assert rate_limit._caller_id(make_request()) == f"ip:{SHARED_IP}"


# ── Forwarded-header handling ─────────────────────────────────────────────


def forwarded(value: str) -> list[tuple[bytes, bytes]]:
    return [(b"x-forwarded-for", value.encode())]


def test_forwarded_for_ignored_from_untrusted_peer():
    request = make_request(headers=forwarded("198.51.100.7"))
    assert rate_limit._client_ip(request) == SHARED_IP


def test_forged_leftmost_forwarded_entry_cannot_rotate_bucket(monkeypatch):
    # A trusted proxy appends the real client address; entries to its left
    # are caller-supplied and must not select the bucket.
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")
    for spoofed in ("198.51.100.1", "198.51.100.2", "user:victim"):
        request = make_request(
            ip="10.20.30.40", headers=forwarded(f"{spoofed}, 192.0.2.55")
        )
        assert rate_limit._client_ip(request) == "192.0.2.55"


def test_trusted_proxy_hops_are_skipped_from_the_right(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")
    request = make_request(
        ip="10.0.0.3", headers=forwarded("192.0.2.55, 10.0.0.1, 10.0.0.2")
    )
    assert rate_limit._client_ip(request) == "192.0.2.55"


def test_all_trusted_chain_uses_the_leftmost_entry(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")
    request = make_request(ip="10.0.0.2", headers=forwarded("10.0.0.9, 10.0.0.1"))
    assert rate_limit._client_ip(request) == "10.0.0.9"


def test_malformed_forwarded_hop_falls_back_to_peer(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")
    request = make_request(ip="10.20.30.40", headers=forwarded("not-an-ip"))
    assert rate_limit._client_ip(request) == "10.20.30.40"


def test_equivalent_ip_spellings_share_one_bucket(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")
    expanded = make_request(
        ip="10.20.30.40", headers=forwarded("2001:0db8:0000:0000:0000:0000:0000:0001")
    )
    compressed = make_request(ip="10.20.30.40", headers=forwarded("2001:db8::1"))
    mapped = make_request(ip="10.20.30.40", headers=forwarded("::ffff:192.0.2.55"))
    plain = make_request(ip="10.20.30.40", headers=forwarded("192.0.2.55"))
    assert rate_limit._client_ip(expanded) == rate_limit._client_ip(compressed)
    assert rate_limit._client_ip(mapped) == rate_limit._client_ip(plain) == "192.0.2.55"


# ── Email-change tier ─────────────────────────────────────────────────────


def tier_for(path: str, method: str = "POST"):
    return next(t for t in rate_limit.TIERS if t.matches(path, method))


@pytest.mark.parametrize(
    "path",
    ["/api/auth/email-change/request", "/api/auth/email-change/verify"],
)
def test_email_change_paths_use_the_dedicated_tier(path):
    tier = tier_for(path)
    assert tier.name == "email_change"
    assert tier.window_seconds == 15 * 60


def test_email_change_tier_is_strict_and_fail_closed(monkeypatch):
    monkeypatch.delenv("RATE_LIMIT_EMAIL_CHANGE_PER_15_MINUTES", raising=False)
    assert rate_limit._int_env("RATE_LIMIT_EMAIL_CHANGE_PER_15_MINUTES", 10) == 10
    tier = tier_for("/api/auth/email-change/request")
    # Far below the general API allowance (120/min) it used to fall into.
    assert tier.limit <= 10
    assert "email_change" in rate_limit.FAIL_CLOSED_TIERS
    names = [t.name for t in rate_limit.TIERS]
    assert names.index("email_change") < names.index("auth") < names.index("api")


async def _ok(request):
    return Response("ok", status_code=200)


async def test_email_change_requests_throttle_per_user(monkeypatch):
    cache = FakeCache()
    monkeypatch.setattr(rate_limit, "_cache", lambda: cache)
    tier = tier_for("/api/auth/email-change/request")
    monkeypatch.setattr(tier, "limit", 3)

    headers = cookie(access_token("changing-user"))
    statuses = []
    for _ in range(4):
        request = make_request(
            "/api/auth/email-change/request", method="POST", headers=headers
        )
        response = await rate_limit.rate_limit_middleware(request, _ok)
        statuses.append(response.status_code)
    assert statuses == [200, 200, 200, 429]
    assert all(
        key.startswith("email_change:user:changing-user:") for key in cache.counts
    )

    # Another user behind the same IP has an untouched bucket.
    other = make_request(
        "/api/auth/email-change/verify",
        method="POST",
        headers=cookie(access_token("other-user")),
    )
    response = await rate_limit.rate_limit_middleware(other, _ok)
    assert response.status_code == 200


async def test_email_change_fails_closed_when_store_is_down(monkeypatch):
    class BrokenStore:
        def increment(self, key, ttl_seconds=None):
            raise ConnectionError("store unreachable")

    monkeypatch.setattr(rate_limit, "_cache", lambda: BrokenStore())
    request = make_request(
        "/api/auth/email-change/request",
        method="POST",
        headers=cookie(access_token("changing-user")),
    )
    response = await rate_limit.rate_limit_middleware(request, _ok)
    assert response.status_code == 503
