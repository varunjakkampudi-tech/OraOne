"""Robots, sitemap discovery and crawl-scope filters."""

from __future__ import annotations

import logging
import re
import urllib.robotparser
from typing import Optional
from urllib.parse import urlparse


from app.services.website_crawler.safety import USER_AGENT, _fetch

log = logging.getLogger("app.crawler")

_SITEMAP_LOC_RE = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.IGNORECASE | re.DOTALL)

_NON_PAGE_EXT = (
    ".pdf",
    ".zip",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".mp4",
    ".mp3",
    ".css",
    ".js",
    ".ico",
    ".woff",
    ".woff2",
    ".ttf",
    ".xml",
    ".json",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".dmg",
    ".exe",
)


def _load_robots(base_url: str) -> Optional[urllib.robotparser.RobotFileParser]:
    """Legacy sync entry point kept for compatibility.

    It deliberately performs no network I/O: RobotFileParser.read() would
    follow redirects with unpinned DNS and no size/time bound (SSRF).
    Callers must use :func:`load_robots` with the pinned fetch path.
    """
    return None


async def load_robots(
    client, base_url: str
) -> Optional[urllib.robotparser.RobotFileParser]:
    """Fetch robots.txt through the pinned, redirect-validating fetch."""
    parsed = urlparse(base_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        status, _ctype, text = await _fetch(client, robots_url)
    except Exception:  # noqa: BLE001 — robots is best-effort
        return None
    if status != 200:
        return None
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(robots_url)
    rp.parse(text.splitlines())
    return rp


async def discover_sitemap_urls(
    client,
    base_url: str,
    limit: int,
    extra_roots: Optional[list[str]] = None,
    allowed_domains: Optional[list[str]] = None,
) -> list[str]:
    """Discover page URLs from sitemaps.

    Reads any ``Sitemap:`` directives declared in robots.txt (``extra_roots`` —
    what Googlebot does) *and* the conventional ``/sitemap.xml`` /
    ``/sitemap_index.xml`` locations, following one level of sitemap-index
    nesting. Aggregates across all of them up to ``limit`` (a site may split its
    URLs across several sitemaps, e.g. ford.com's parts/accessories sitemaps).
    """
    parsed = urlparse(base_url)
    roots: list[str] = []
    for r in list(extra_roots or []) + [
        f"{parsed.scheme}://{parsed.netloc}/sitemap.xml",
        f"{parsed.scheme}://{parsed.netloc}/sitemap_index.xml",
    ]:
        if r and r not in roots:
            roots.append(r)

    found: list[str] = []
    seen_child: set[str] = set()
    for root in roots:
        if len(found) >= limit:
            break
        # Sitemap roots/children are site-supplied URLs: never fetch (with
        # site credentials) a host outside the crawl scope.
        if not _same_site(root, base_url, allowed_domains or []):
            continue
        try:
            status, ctype, text = await _fetch(client, root)
        except Exception:  # noqa: BLE001
            continue
        if status != 200 or ("xml" not in ctype and "<loc>" not in text):
            continue
        for loc in _SITEMAP_LOC_RE.findall(text):
            loc = loc.strip()
            if loc.endswith(".xml"):
                if loc in seen_child or not _same_site(
                    loc, base_url, allowed_domains or []
                ):
                    continue
                seen_child.add(loc)
                try:
                    s2, _c2, t2 = await _fetch(client, loc)
                    if s2 == 200:
                        found.extend(u.strip() for u in _SITEMAP_LOC_RE.findall(t2))
                except Exception:  # noqa: BLE001
                    continue
            else:
                found.append(loc)
            if len(found) >= limit:
                break
    # de-dupe, preserve order
    out: list[str] = []
    s: set[str] = set()
    for u in found:
        if u not in s:
            s.add(u)
            out.append(u)
    return out[:limit]


def _same_site(url: str, base: str, allowed_domains: list[str]) -> bool:
    h = urlparse(url).hostname or ""
    bh = urlparse(base).hostname or ""
    if not h:
        return False
    if h == bh:
        return True
    if allowed_domains and any(h == d or h.endswith("." + d) for d in allowed_domains):
        return True
    # allow subdomains of the base registrable host by default
    return h.endswith("." + bh) or bh.endswith("." + h)


def _path_allowed(url: str, include: list[str], exclude: list[str]) -> bool:
    path = urlparse(url).path or "/"
    if exclude and any(path.startswith(p) for p in exclude):
        return False
    if include:
        return any(path.startswith(p) for p in include)
    return True


def _looks_like_page(url: str) -> bool:
    path = urlparse(url).path.lower()
    return not path.endswith(_NON_PAGE_EXT)


def _auth_headers(auth: dict) -> tuple[dict, Optional[tuple]]:
    """Build (headers, basic_auth) from a website auth_config dict."""
    headers: dict[str, str] = {"User-Agent": USER_AGENT}
    basic = None
    if not auth:
        return headers, basic
    atype = (auth.get("type") or "").lower()
    if atype in ("bearer", "token") and auth.get("token"):
        headers["Authorization"] = f"Bearer {auth['token']}"
    elif atype == "basic" and auth.get("username"):
        basic = (auth.get("username", ""), auth.get("password", ""))
    elif atype == "cookie" and auth.get("value"):
        headers["Cookie"] = auth["value"]
    elif atype in ("api_key", "header") and auth.get("header"):
        headers[auth["header"]] = auth.get("value", "")
    return headers, basic
