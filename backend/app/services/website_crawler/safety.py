"""SSRF-safe URL validation and pinned fetching for the crawler."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
from urllib.parse import urljoin, urlparse


from app.services.egress_guard import (
    REASON_UNRESOLVABLE,
    PinnedTarget,
    UnsafeDestinationError,
    pinned_request_capped,
    resolve_public_target,
)

log = logging.getLogger("app.crawler")

USER_AGENT = "OraOneBot/1.0 (+https://oraone.in/bot)"
FETCH_TIMEOUT = 15.0
MAX_BYTES = 5 * 1024 * 1024  # 5 MB cap per page
HARD_PAGE_CAP = 100_000  # absolute ceiling regardless of user setting
MAX_WORKERS = 6  # hard ceiling on parallel workers (DB-pool aware)
DEFAULT_TARGET = 5  # initial adaptive concurrency (all workers pre-open a
# DB session regardless, so a high start target is a
# pure speed win — the controller still backs off on
# error/latency spikes and per-host politeness applies)
CLAIM_BATCH = 4  # URLs a worker leases from the frontier at once
HEARTBEAT_EVERY = 2.0  # seconds between adaptive-controller ticks
STALE_LEASE_SECONDS = 120  # reclaim URLs leased by a dead worker after this
# Some sites publish an enormous robots.txt Crawl-delay (e.g. ford.com asks for
# 10s). Honouring it verbatim serialises a whole-site crawl to one page every N
# seconds and looks broken. Googlebot ignores Crawl-delay outright; we honour it
# only up to this small, still-polite ceiling.
MAX_ROBOTS_CRAWL_DELAY = 2.0  # seconds


class URLValidationError(ValueError):
    """Raised when a URL fails safety/format validation."""


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def _host_is_safe(host: str) -> bool:
    """Resolve ``host`` and require every address to be a public IP."""
    if not host:
        return False
    low = host.lower()
    if low in ("localhost",) or low.endswith(".local") or low.endswith(".internal"):
        return False
    # Literal IP?
    try:
        ipaddress.ip_address(host)
        return _is_public_ip(host)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError, OSError):
        return False
    addrs = {info[4][0] for info in infos}
    return bool(addrs) and all(_is_public_ip(str(a)) for a in addrs)


def validate_url(raw: str, *, require_safe_host: bool = True) -> str:
    """Normalise + validate a crawl URL. Returns the cleaned URL.

    Rejects non-http(s) schemes and (optionally) hosts that resolve to
    private / loopback / reserved addresses (SSRF protection).
    """
    raw = (raw or "").strip()
    if not raw:
        raise URLValidationError("URL is required.")
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise URLValidationError("Only http and https URLs are supported.")
    if not parsed.hostname:
        raise URLValidationError("URL has no host.")
    if require_safe_host and not _host_is_safe(parsed.hostname):
        raise URLValidationError(
            "URL host is not reachable on the public internet (or is a private address)."
        )
    return parsed.geturl()


async def _pin_public_target(url: str) -> PinnedTarget:
    """Resolve and validate a crawl hop, returning a connection pinned to it."""
    try:
        return await asyncio.to_thread(resolve_public_target, url)
    except UnsafeDestinationError as exc:
        if exc.reason == REASON_UNRESOLVABLE:
            raise URLValidationError("URL host could not be resolved.") from exc
        raise URLValidationError(
            "URL host is not reachable on the public internet (or is a private address)."
        ) from exc


async def _fetch(client, url: str) -> tuple[int, str, str]:
    """GET a URL with SSRF validation on every redirect hop.

    Validating only the initial hostname is unsafe because an attacker can
    redirect a public URL to loopback/private/link-local space. Each target is
    resolved and checked before the next request.
    """
    current = validate_url(url, require_safe_host=False)
    initial = urlparse(current)
    initial_origin = (initial.scheme, initial.hostname, initial.port)
    resp = None
    for _ in range(5):
        # Resolve once, validate every address, and connect to that address.
        # The connection cannot be rebound to a private IP between the check
        # and the request because the request never resolves the hostname.
        target = await _pin_public_target(current)
        hop = urlparse(current)
        kwargs: dict = {}
        if (hop.scheme, hop.hostname, hop.port) != initial_origin:
            # Never leak site credentials to a redirect target: blank every
            # client-default header except harmless negotiation headers and
            # disable client Basic auth for this hop.
            safe = {"user-agent", "accept", "accept-language", "accept-encoding"}
            kwargs["headers"] = {
                name: ""
                for name in getattr(client, "headers", {})
                if name.lower() not in safe
            }
            kwargs["auth"] = None
        # Bound the body while reading: truncating a buffered response
        # would let a hostile page allocate unbounded memory first.
        resp = await pinned_request_capped(
            client,
            "GET",
            target,
            max_bytes=MAX_BYTES,
            follow_redirects=False,
            **kwargs,
        )
        if resp.status_code not in {301, 302, 303, 307, 308}:
            break
        location = resp.headers.get("location")
        if not location:
            break
        current = validate_url(urljoin(current, location), require_safe_host=False)
    if resp is None:
        raise URLValidationError("No response received.")
    ctype = resp.headers.get("content-type", "")
    raw = resp.content
    try:
        text = raw.decode(resp.encoding or "utf-8", errors="replace")
    except (LookupError, TypeError):
        text = raw.decode("utf-8", errors="replace")
    return resp.status_code, ctype, text


def is_safe_render_request(url: str) -> bool:
    """Return whether a browser-rendered request is safe to allow.

    This pure helper keeps the Playwright SSRF policy directly testable
    without requiring a browser binary in the backend unit-test environment.
    """
    scheme = urlparse(url).scheme.lower()
    if scheme in {"about", "data", "blob"}:
        return True
    try:
        validate_url(url)
    except URLValidationError:
        return False
    return True
