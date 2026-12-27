"""Pinned outbound destinations for user-supplied URLs (SSRF hardening).

Checking a hostname and then letting the HTTP client resolve it again leaves a
DNS-rebinding window: the second answer can be a private address. This module
resolves a host once, rejects the destination unless every address is public,
and returns a target whose URL names the validated IP literal. The original
hostname is kept in the Host header and in TLS SNI, so virtual hosting and
certificate verification behave as before.
"""

from __future__ import annotations

import ipaddress
import json
import socket
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlsplit, urlunsplit

import httpx

REASON_UNRESOLVABLE = "unresolvable"
REASON_NON_PUBLIC = "non_public"


class UnsafeDestinationError(ValueError):
    """The URL does not point at an allowed public http(s) destination."""

    def __init__(self, reason: str, message: str = "") -> None:
        super().__init__(message or reason)
        self.reason = reason


@dataclass(frozen=True)
class PinnedTarget:
    """A URL whose host has been replaced by a validated IP address."""

    url: str
    address: Optional[str] = None
    host_header: Optional[str] = None
    sni_hostname: Optional[str] = None

    def headers(self) -> dict[str, str]:
        return {"Host": self.host_header} if self.host_header else {}

    def extensions(self) -> dict[str, Any]:
        return {"sni_hostname": self.sni_hostname} if self.sni_hostname else {}


def is_public_address(raw: str) -> bool:
    """True only for globally routable unicast addresses."""
    try:
        ip = ipaddress.ip_address(raw.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
        or not ip.is_global
    )


def resolve_public_addresses(host: str, port: int) -> list[str]:
    """Resolve ``host`` once and require every returned address to be public."""
    if not host:
        raise UnsafeDestinationError(REASON_UNRESOLVABLE, "host is required")
    try:
        ipaddress.ip_address(host)
        addresses = [host]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
        except (OSError, UnicodeError) as exc:
            raise UnsafeDestinationError(
                REASON_UNRESOLVABLE, "host could not be resolved"
            ) from exc
        addresses = []
        for info in infos:
            address = str(info[4][0])
            if address not in addresses:
                addresses.append(address)
    if not addresses:
        raise UnsafeDestinationError(REASON_UNRESOLVABLE, "host could not be resolved")
    if not all(is_public_address(address) for address in addresses):
        raise UnsafeDestinationError(
            REASON_NON_PUBLIC,
            "host resolves to a private, loopback, reserved, or link-local address",
        )
    return addresses


def resolve_public_target(url: str, *, allow_plain_local: bool = False) -> PinnedTarget:
    """Validate ``url`` and pin it to the single address that was validated.

    ``allow_plain_local`` is for development-only callers that deliberately
    reach a local receiver; the URL is then returned unchanged and unpinned.
    """
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if not host:
        raise UnsafeDestinationError("no_host", "URL has no host.")
    if allow_plain_local:
        return PinnedTarget(url=url)
    if scheme not in ("http", "https"):
        raise UnsafeDestinationError("scheme", "URL must use http or https.")
    port = parts.port or (443 if scheme == "https" else 80)
    addresses = resolve_public_addresses(host, port)
    address = addresses[0]
    pinned_host = f"[{address}]" if ":" in address else address
    netloc = f"{pinned_host}:{parts.port}" if parts.port else pinned_host
    pinned_url = urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
    display_host = f"[{host}]" if ":" in host else host
    host_header = f"{display_host}:{parts.port}" if parts.port else display_host
    return PinnedTarget(
        url=pinned_url,
        address=address,
        host_header=host_header,
        sni_hostname=host if scheme == "https" else None,
    )


def pinned_stream(client: Any, method: str, target: PinnedTarget, **kwargs: Any) -> Any:
    """Open a streaming request to a pinned target through an httpx client.

    Same Host/SNI pinning as :func:`pinned_request`, for callers that must
    bound the response body while reading it instead of buffering it whole.
    Returns the client's stream context manager.
    """
    headers = {**(kwargs.pop("headers", None) or {}), **target.headers()}
    extensions = {**(kwargs.pop("extensions", None) or {}), **target.extensions()}
    return client.stream(
        method, target.url, headers=headers, extensions=extensions, **kwargs
    )


async def pinned_request(
    client: Any, method: str, target: PinnedTarget, **kwargs: Any
) -> Any:
    """Send one request to a pinned target through an httpx client.

    Caller headers and extensions are merged first so the Host header and SNI
    always come from the validated target.

    The whole response body is buffered by the client, so callers facing a
    remote server they do not control must use
    :func:`pinned_request_capped` instead.
    """
    headers = {**(kwargs.pop("headers", None) or {}), **target.headers()}
    extensions = {**(kwargs.pop("extensions", None) or {}), **target.extensions()}
    send = getattr(client, method.lower())
    return await send(target.url, headers=headers, extensions=extensions, **kwargs)


@dataclass(frozen=True)
class PinnedResponse:
    """Status, headers and at most ``max_bytes`` of a pinned response body."""

    status_code: int
    headers: Any
    content: bytes
    encoding: Optional[str] = None

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300


async def pinned_request_capped(
    client: Any,
    method: str,
    target: PinnedTarget,
    *,
    max_bytes: int,
    **kwargs: Any,
) -> PinnedResponse:
    """Send one pinned request, reading at most ``max_bytes`` of the body.

    Truncating after a buffered read does not bound memory: a hostile or
    broken remote server can force the client to allocate an arbitrarily
    large (or endless) body first. Streaming and stopping at the cap bounds
    allocation to roughly ``max_bytes`` plus one chunk; the cap applies
    after content-decoding, so a compressed body cannot expand past it.
    Callers that only need the status pass a small cap and discard the body.
    """
    chunks: list[bytes] = []
    total = 0
    async with pinned_stream(client, method, target, **kwargs) as resp:
        status_code = resp.status_code
        headers = resp.headers
        encoding = resp.encoding
        async for chunk in resp.aiter_bytes():
            chunks.append(chunk[: max_bytes - total])
            total += len(chunks[-1])
            if total >= max_bytes:
                break
    return PinnedResponse(
        status_code=status_code,
        headers=headers,
        content=b"".join(chunks),
        encoding=encoding,
    )


# ── fixed-host provider responses ────────────────────────────────────────────
#
# Provider APIs (Twilio, Meta, Telegram, Google, OAuth token endpoints,
# embeddings, mail, captcha, speech) are fixed hosts, so they need no SSRF
# pinning. Their response bodies still must be bounded while reading: the
# plain ``client.post``/``httpx.get`` helpers buffer the whole body first,
# so a broken or hostile provider endpoint could force unbounded memory use
# before any size check ran. The helpers below stream and stop at the cap;
# the cap applies after content-decoding, so a compressed body cannot expand
# past it.

#: Body is discarded; only the status code matters.
STATUS_ONLY_MAX_BYTES = 64 * 1024
#: One small JSON object (a message/call receipt, a token, a profile node).
#: Legitimate responses are a few kilobytes; this is generous headroom.
JSON_MAX_BYTES = 256 * 1024


@dataclass(frozen=True)
class CappedResponse:
    """Status, headers and at most ``max_bytes`` of a provider response body.

    ``truncated`` is True when the body was longer than the cap. Callers
    whose payload must be whole (documents, audio) treat truncation as a
    failure; status-only and JSON callers may ignore it, because a cut JSON
    document fails to parse and a discarded body needs no integrity.
    """

    status_code: int
    headers: Any
    content: bytes
    encoding: Optional[str] = None
    truncated: bool = False
    _method: str = "GET"
    _url: str = ""

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    @property
    def text(self) -> str:
        return self.content.decode(self.encoding or "utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.content)

    def raise_for_status(self) -> None:
        if self.status_code < 400:
            return
        request = httpx.Request(self._method, self._url or "https://provider.invalid/")
        response = httpx.Response(
            self.status_code, content=self.content, request=request
        )
        raise httpx.HTTPStatusError(
            f"Provider returned HTTP {self.status_code}.",
            request=request,
            response=response,
        )


async def provider_request_capped(
    client: Any, method: str, url: str, *, max_bytes: int, **kwargs: Any
) -> CappedResponse:
    """Send one request through ``client``, reading at most ``max_bytes``."""
    chunks: list[bytes] = []
    total = 0
    truncated = False
    async with client.stream(method, url, **kwargs) as resp:
        status_code = resp.status_code
        headers = resp.headers
        encoding = resp.encoding
        async for chunk in resp.aiter_bytes():
            room = max_bytes + 1 - total
            if len(chunk) > room:
                chunks.append(chunk[:room])
                total += room
                truncated = True
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > max_bytes:
                truncated = True
                break
    return CappedResponse(
        status_code=status_code,
        headers=headers,
        content=b"".join(chunks)[:max_bytes],
        encoding=encoding,
        truncated=truncated,
        _method=method,
        _url=url,
    )


def provider_request_capped_sync(
    method: str,
    url: str,
    *,
    max_bytes: int,
    timeout: float = 30.0,
    transport: Optional[httpx.BaseTransport] = None,
    **kwargs: Any,
) -> CappedResponse:
    """Synchronous twin of :func:`provider_request_capped`."""
    chunks: list[bytes] = []
    total = 0
    truncated = False
    with httpx.Client(timeout=timeout, transport=transport) as client:
        with client.stream(method, url, **kwargs) as resp:
            status_code = resp.status_code
            headers = resp.headers
            encoding = resp.encoding
            for chunk in resp.iter_bytes():
                room = max_bytes + 1 - total
                if len(chunk) > room:
                    chunks.append(chunk[:room])
                    total += room
                    truncated = True
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > max_bytes:
                    truncated = True
                    break
    return CappedResponse(
        status_code=status_code,
        headers=headers,
        content=b"".join(chunks)[:max_bytes],
        encoding=encoding,
        truncated=truncated,
        _method=method,
        _url=url,
    )
