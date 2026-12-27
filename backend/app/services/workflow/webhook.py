"""Webhook workflow step and its SSRF guard.

Webhook URLs must be https and resolve only to public addresses; the one
exception is plain http to ``localhost`` in a development environment.
The request itself is pinned to the validated address (see
``egress_guard``) so DNS cannot be rebound between check and connect.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Any
from urllib.parse import urlsplit

from app.core.config import settings
from app.services.workflow.common import StepFailed, _render, _safe_json

_WEBHOOK_TIMEOUT_SECONDS = 15.0


_WEBHOOK_LOCAL_HOST = "localhost"


def _is_development() -> bool:
    return settings.is_development


def _is_blocked_address(raw: str) -> bool:
    """True for any address a webhook must never reach: internal, reserved or non-public."""
    ip = ipaddress.ip_address(raw.split("%", 1)[0])  # drop an IPv6 zone id if present
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_loopback
        or ip.is_link_local  # includes 169.254.0.0/16 (cloud metadata)
        or ip.is_private  # RFC 1918 and fc00::/7
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
        or not ip.is_global
    )


async def _assert_public_webhook_target(url: str) -> None:
    """Refuse webhook URLs that are not https or that resolve to a non-public address.

    Every address returned by the resolver is checked, for IPv4 and IPv6. The one
    exception is plain http to ``localhost`` in a development environment.
    """
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if not host:
        raise ValueError("webhook url has no host.")
    if host == _WEBHOOK_LOCAL_HOST and _is_development():
        return
    if parts.scheme != "https":
        raise ValueError("webhook url must use https.")

    port = parts.port or 443
    try:
        infos = await asyncio.to_thread(
            socket.getaddrinfo, host, port, 0, socket.SOCK_STREAM
        )
    except OSError as exc:
        raise ValueError("webhook host could not be resolved.") from exc
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise ValueError("webhook host could not be resolved.")
    if any(_is_blocked_address(str(addr)) for addr in addresses):
        raise ValueError(
            "webhook url resolves to a private or internal address and was not called."
        )


async def _step_webhook(cfg: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    url = _render(str(cfg.get("url", "")), context).strip()
    if not url or not url.lower().startswith(("http://", "https://")):
        raise ValueError("webhook step requires an http(s) 'url'.")
    import httpx

    from app.services.egress_guard import (
        UnsafeDestinationError,
        pinned_request_capped,
        resolve_public_target,
    )

    # Resolve once, validate every address and connect to that validated IP so
    # the request cannot be rebound to a private address after the check.
    allow_plain_local = (
        urlsplit(url).hostname or ""
    ).lower() == _WEBHOOK_LOCAL_HOST and _is_development()
    if not allow_plain_local and urlsplit(url).scheme != "https":
        raise ValueError("webhook url must use https.")
    try:
        target = await asyncio.to_thread(
            resolve_public_target, url, allow_plain_local=allow_plain_local
        )
    except UnsafeDestinationError as exc:
        if exc.reason == "unresolvable":
            raise ValueError("webhook host could not be resolved.") from exc
        raise ValueError(
            "webhook url resolves to a private or internal address and was not called."
        ) from exc
    payload = cfg.get("payload")
    if isinstance(payload, str):
        payload = {"text": _render(payload, context)}
    elif isinstance(payload, dict):
        payload = {
            k: _render(str(v), context) if isinstance(v, str) else v
            for k, v in payload.items()
        }
    else:
        payload = {"context": _safe_json(context)}

    try:
        async with httpx.AsyncClient(
            timeout=_WEBHOOK_TIMEOUT_SECONDS, follow_redirects=False
        ) as client:
            # Only the status code is used; never buffer the whole response.
            resp = await pinned_request_capped(
                client, "POST", target, max_bytes=64 * 1024, json=payload
            )
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        # The connection was never made, so nothing was sent and a retry is safe.
        raise StepFailed(
            "The webhook could not be reached.", {"dispatched": False}
        ) from exc
    except httpx.HTTPError as exc:
        # The request may have reached the receiver, so it must not be sent again.
        raise StepFailed(
            "The webhook request failed after it was sent.", {"dispatched": True}
        ) from exc
    return {
        "status_code": resp.status_code,
        "ok": resp.is_success,
        "text": f"HTTP {resp.status_code}",
    }
