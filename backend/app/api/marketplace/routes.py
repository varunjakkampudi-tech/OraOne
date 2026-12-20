"""AI Marketplace API — Phase Z.

A curated, in-code catalogue (:mod:`app.services.marketplace`) of installable
building blocks: agent templates, integrations and workflows.

* ``GET    /api/marketplace/categories``               — catalogue facets
* ``GET    /api/marketplace/listings``                 — browse/search the catalogue
* ``GET    /api/marketplace/listings/{slug}``          — one listing
* ``POST   /api/marketplace/listings/{slug}/install``  — install into the active project
* ``GET    /api/marketplace/installations``            — what this org has installed
* ``DELETE /api/marketplace/installations/{id}``       — uninstall

Installing an ``agent_template`` provisions a real :class:`Agent` (+ config) in
the active project so the tenant has a working agent immediately.

Implementation split into ``schemas``, ``helpers``, ``listings`` (catalogue
browsing), ``installations`` (list/install/uninstall) and ``reviews``; this
module assembles the router in the original registration order and
re-exports the endpoint functions, schemas and helpers so existing imports
keep working.
"""

from fastapi import APIRouter

from app.api.marketplace import installations, listings, reviews
from app.api.marketplace.schemas import (
    InstallationRead,
    InstallResponse,
    ListingDetail,
    ListingRead,
    RequirementRead,
    ReviewCreate,
    ReviewListResponse,
    ReviewRead,
)
from app.api.marketplace.helpers import (
    _author_name,
    _installed_slugs,
    _integration_states,
    _ratings_for,
    _requirement_reads,
    _to_listing_read,
    _to_review_read,
    REVIEW_ANONYMOUS_NAME,
)
from app.api.marketplace.listings import (
    get_listing,
    list_categories,
    list_listings,
)
from app.api.marketplace.installations import (
    install_listing,
    list_installations,
    uninstall_listing,
)
from app.api.marketplace.reviews import (
    delete_review,
    list_reviews,
    upsert_review,
)
from app.services import marketplace as catalog

# No prefix here: the sub-routers carry ``/api/marketplace`` and this
# FastAPI version applies an including router's prefix to included
# routes, which would double it.
router = APIRouter(tags=["marketplace"])
router.include_router(listings.router)
router.include_router(installations.router)
router.include_router(reviews.router)

__all__ = [
    "_author_name",
    "_installed_slugs",
    "_integration_states",
    "_ratings_for",
    "_requirement_reads",
    "_to_listing_read",
    "_to_review_read",
    "catalog",
    "delete_review",
    "get_listing",
    "install_listing",
    "InstallationRead",
    "InstallResponse",
    "list_categories",
    "list_installations",
    "list_listings",
    "list_reviews",
    "ListingDetail",
    "ListingRead",
    "RequirementRead",
    "REVIEW_ANONYMOUS_NAME",
    "ReviewCreate",
    "ReviewListResponse",
    "ReviewRead",
    "router",
    "uninstall_listing",
    "upsert_review",
]
