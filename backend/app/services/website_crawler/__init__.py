"""Website crawling engine (R3).

Turns a website into searchable knowledge:

    validate → robots.txt → sitemap → recursive crawl → extract → clean →
    markdown → chunk → embed → document_chunks (RAG-ready)

Design goals
------------
* **Dependency-free extraction.** Uses ``httpx`` (already a dependency)
  for async fetching and the stdlib ``html.parser`` for a robust
  HTML→markdown conversion that strips nav/header/footer/script/style.
  No BeautifulSoup / Playwright / trafilatura required, so it deploys
  anywhere the API runs.
* **SSRF-safe.** Every URL is validated: only http(s), public DNS, no
  loopback / private / link-local / reserved IPs.
* **Incremental.** Page content is checksummed; unchanged pages are
  skipped on recrawl (no re-embedding) — a major cost saver.
* **Tenant-scoped.** Pages + chunks carry ``organization_id`` and
  ``knowledge_base_id`` so website knowledge is isolated and retrievable
  through the same RAG path as uploaded documents.

Implementation lives in submodules (``safety``, ``discovery``, ``engine``,
``runner``); this package re-exports every name the former single module
exposed so existing imports keep working.
"""

import logging
import socket

from app.services.website_content import classify_url, html_to_markdown
from app.services.website_crawler.discovery import (
    _auth_headers,
    _load_robots,
    _looks_like_page,
    _path_allowed,
    _same_site,
    discover_sitemap_urls,
)
from app.services.website_crawler.engine import (
    _Engine,
    _add_log,
    _bump,
    _flush_counts,
    _is_deadlock,
    _log,
    _maker,
    _next_crawl_at,
)
from app.services.website_crawler.runner import (
    _controller,
    _fetch_page,
    _finalize,
    _mark_deleted_pages,
    _persist_page,
    _politeness,
    _process_one,
    _render_html,
    _seed_and_run,
    _worker,
    run_crawl,
)
from app.services.website_crawler.safety import (
    CLAIM_BATCH,
    DEFAULT_TARGET,
    FETCH_TIMEOUT,
    HARD_PAGE_CAP,
    HEARTBEAT_EVERY,
    MAX_BYTES,
    MAX_ROBOTS_CRAWL_DELAY,
    MAX_WORKERS,
    STALE_LEASE_SECONDS,
    USER_AGENT,
    URLValidationError,
    _fetch,
    _host_is_safe,
    _is_public_ip,
    _pin_public_target,
    is_safe_render_request,
    validate_url,
)

log = logging.getLogger("app.crawler")

__all__ = [
    "validate_url",
    "URLValidationError",
    "html_to_markdown",
    "classify_url",
    "discover_sitemap_urls",
    "run_crawl",
    "is_safe_render_request",
    "socket",
    "log",
    "_auth_headers",
    "_load_robots",
    "_looks_like_page",
    "_path_allowed",
    "_same_site",
    "_Engine",
    "_add_log",
    "_bump",
    "_flush_counts",
    "_is_deadlock",
    "_log",
    "_maker",
    "_next_crawl_at",
    "_controller",
    "_fetch_page",
    "_finalize",
    "_mark_deleted_pages",
    "_persist_page",
    "_politeness",
    "_process_one",
    "_render_html",
    "_seed_and_run",
    "_worker",
    "CLAIM_BATCH",
    "DEFAULT_TARGET",
    "FETCH_TIMEOUT",
    "HARD_PAGE_CAP",
    "HEARTBEAT_EVERY",
    "MAX_BYTES",
    "MAX_ROBOTS_CRAWL_DELAY",
    "MAX_WORKERS",
    "STALE_LEASE_SECONDS",
    "USER_AGENT",
    "_fetch",
    "_host_is_safe",
    "_is_public_ip",
    "_pin_public_target",
]
