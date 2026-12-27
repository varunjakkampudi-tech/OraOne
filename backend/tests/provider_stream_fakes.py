"""Stream-seam fakes for fixed-host provider calls.

Provider responses are read through ``client.stream`` with a size cap, so a
fake installed on ``AsyncClient.post``/``httpx.post`` is never called and the
test would reach the real network. These helpers adapt the older fake shape
(an async callable returning an object with ``status_code`` and optionally
``json()``/``text``) onto the streaming seam, and the older synchronous fake
shape onto a mock transport.
"""

from __future__ import annotations

import inspect
import json as json_module
from types import SimpleNamespace
from urllib.parse import parse_qsl

import httpx


def _body_of(result) -> bytes:
    json_method = getattr(result, "json", None)
    if callable(json_method):
        try:
            return json_module.dumps(json_method()).encode()
        except ValueError:
            return b"not json"
    text = getattr(result, "text", None)
    if isinstance(text, str):
        return text.encode()
    return b""


def stream_of(fake):
    """Adapt an async ``fake(self, url, **kwargs)`` to ``AsyncClient.stream``."""

    def stream(self, method, url, **kwargs):
        class _Stream:
            async def __aenter__(self):
                result = await fake(self, url, **kwargs)
                body = _body_of(result)

                async def aiter_bytes():
                    yield body

                return SimpleNamespace(
                    status_code=result.status_code,
                    headers={},
                    encoding="utf-8",
                    aiter_bytes=aiter_bytes,
                )

            async def __aexit__(self, *args):
                return False

        return _Stream()

    return stream


def sync_client_factory(post=None, get=None):
    """Adapt sync ``post``/``get`` fakes to an ``httpx.Client`` factory.

    Each fake keeps its old signature (``url`` plus whichever of ``headers``,
    ``data``, ``json``, ``auth``, ``timeout`` it declares) and returns either
    an ``httpx.Response`` or an object with ``status_code`` and ``json()``.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        fake = post if request.method == "POST" else get
        if fake is None:  # pragma: no cover - a test wired only one verb
            raise AssertionError(f"unexpected provider {request.method}")
        content = request.content or b""
        available = {
            "headers": (
                {"Authorization": request.headers["authorization"]}
                if "authorization" in request.headers
                else {}
            ),
            "data": dict(parse_qsl(content.decode(errors="replace"))),
            "json": (
                json_module.loads(content)
                if content and "json" in request.headers.get("content-type", "")
                else None
            ),
            "auth": None,
            "timeout": None,
        }
        params = inspect.signature(fake).parameters
        kwargs = {
            name: value
            for name, value in available.items()
            if name in params
            or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
        }
        result = fake(str(request.url), **kwargs)
        if isinstance(result, httpx.Response):
            return httpx.Response(
                result.status_code, content=result.content, headers=result.headers
            )
        return httpx.Response(result.status_code, json=result.json())

    real_client = httpx.Client

    def factory(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    return factory
