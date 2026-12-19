"""Focused tests for the HTML extraction split out of ``website_crawler``.

``website_content`` holds the pure extraction/classification helpers;
``website_crawler`` re-exports them so existing imports keep working.
"""

from app.services import website_content, website_crawler
from app.services.website_content import classify_url, html_to_markdown

_HTML = """<html lang="en"><head><title>Acme Docs</title>
<meta name="description" content="Guides and API reference">
<link rel="canonical" href="/docs/home"></head>
<body><nav>Menu junk</nav><script>var x = 1;</script>
<h1>Getting started</h1><p>Welcome to <strong>Acme</strong>.</p>
<ul><li>First</li><li>Second</li></ul>
<p><a href="/pricing">Pricing</a></p><footer>Footer junk</footer></body></html>"""


def test_html_to_markdown_extracts_content_and_metadata():
    result = html_to_markdown(_HTML, "https://example.com/docs/home")

    assert result["title"] == "Acme Docs"
    assert result["description"] == "Guides and API reference"
    assert result["language"] == "en"
    assert result["canonical"] == "https://example.com/docs/home"
    assert result["links"] == ["https://example.com/pricing"]
    assert "# Getting started" in result["markdown"]
    assert "Welcome to **Acme**." in result["markdown"]
    assert "- First" in result["markdown"]
    assert "Welcome to Acme." in result["text"]
    # Boilerplate regions are stripped.
    for junk in ("Menu junk", "Footer junk", "var x"):
        assert junk not in result["markdown"]


def test_html_to_markdown_tolerates_malformed_html():
    result = html_to_markdown("<p>unclosed <b>bold", "https://example.com/")
    assert "unclosed" in result["text"]


def test_classify_url_by_path():
    assert classify_url("https://example.com/docs/intro") == "documentation"
    assert classify_url("https://example.com/pricing") == "pricing"
    assert classify_url("https://example.com/blog/post-1") == "blog"
    assert classify_url("https://example.com/privacy") == "legal"
    assert classify_url("https://example.com/random") is None


def test_website_crawler_reexports_extracted_helpers():
    # Public import surface is unchanged by the split.
    assert website_crawler.html_to_markdown is website_content.html_to_markdown
    assert website_crawler.classify_url is website_content.classify_url
    assert "html_to_markdown" in website_crawler.__all__
    assert "classify_url" in website_crawler.__all__
