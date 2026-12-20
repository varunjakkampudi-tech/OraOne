"""Websites routes split: module ownership + route inventory pins."""

from __future__ import annotations

from app.api.websites import crawl, crud, pages, routes


def test_endpoint_ownership() -> None:
    assert crud.create_website.__module__ == "app.api.websites.crud"
    assert crawl.crawl_website.__module__ == "app.api.websites.crawl"
    assert pages.list_pages.__module__ == "app.api.websites.pages"
    assert routes.create_website is crud.create_website
    assert routes.website_analytics is pages.website_analytics


def test_route_inventory_unchanged() -> None:
    paths = {
        route.path
        for module in (crud, crawl, pages)
        for route in module.router.routes
        if hasattr(route, "path")
    }
    assert "/api/websites" in paths
    assert any(path.endswith("/analytics") for path in paths)
    assert any(path.endswith("/pages") for path in paths)
