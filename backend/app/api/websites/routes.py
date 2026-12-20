"""Website Crawling API (R3).

Endpoints
---------
* ``POST   /api/websites``                  — register a website + (optionally) start a crawl
* ``GET    /api/websites``                  — list (paginated, filterable)
* ``GET    /api/websites/{id}``             — get one
* ``PUT    /api/websites/{id}``             — partial update
* ``DELETE /api/websites/{id}``             — soft delete (owner/admin)
* ``POST   /api/websites/{id}/crawl``       — start / re-run a crawl (background)
* ``POST   /api/websites/{id}/recrawl``     — alias for crawl (force full re-crawl)
* ``POST   /api/websites/{id}/pause``       — mark paused
* ``POST   /api/websites/{id}/resume``      — mark ready/paused→ready
* ``GET    /api/websites/{id}/pages``       — list crawled pages
* ``GET    /api/websites/{id}/pages/{pid}`` — page detail (markdown)
* ``GET    /api/websites/{id}/jobs``        — crawl job history
* ``GET    /api/websites/{id}/jobs/{jid}/logs`` — crawl logs for a job
* ``GET    /api/websites/{id}/analytics``   — coverage analytics

Crawling runs in a FastAPI background task; the job row is polled by the
UI for live progress. Every URL is SSRF-validated before registration.
Implementation split into ``crud``, ``crawl``, ``pages`` and
``helpers``; this module assembles the router and re-exports the
endpoint functions so existing imports keep working.
"""

from fastapi import APIRouter

from app.api.websites import crawl, crud, pages
from app.api.websites.crawl import (
    cancel_website,
    crawl_website,
    pause_website,
    recrawl_website,
    resume_website,
)
from app.api.websites.crud import (
    create_website,
    delete_website,
    get_website,
    list_websites,
    update_website,
)
from app.api.websites.helpers import (
    _kb_for_org,
    _start_crawl,
    _validate_choice,
    _website_for_org,
)
from app.api.websites.pages import (
    get_page,
    list_job_logs,
    list_jobs,
    list_pages,
    website_analytics,
)

router = APIRouter(tags=["websites"])
router.include_router(crud.router)
router.include_router(crawl.router)
router.include_router(pages.router)

__all__ = [
    "_kb_for_org",
    "_start_crawl",
    "_validate_choice",
    "_website_for_org",
    "cancel_website",
    "crawl_website",
    "create_website",
    "delete_website",
    "get_page",
    "get_website",
    "list_job_logs",
    "list_jobs",
    "list_pages",
    "list_websites",
    "pause_website",
    "recrawl_website",
    "resume_website",
    "router",
    "update_website",
    "website_analytics",
]
