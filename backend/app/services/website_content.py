"""HTML content extraction for the website crawler.

Pure, dependency-free helpers split out of ``website_crawler``: turning a
fetched page into markdown/plain text/metadata/links, and classifying a
page URL by its path. No network, database or tenant state lives here;
``website_crawler`` re-exports ``html_to_markdown`` and ``classify_url``
so existing imports keep working unchanged.
"""

from __future__ import annotations

import logging
import re
from html.parser import HTMLParser
from typing import Optional
from urllib.parse import urldefrag, urljoin, urlparse

# Same logger name as website_crawler: extraction warnings were emitted
# there before the split and log routing must not change.
log = logging.getLogger("app.crawler")


# ────────────────────────── HTML → markdown ──────────────────────────

_SKIP_TAGS = {
    "script",
    "style",
    "nav",
    "header",
    "footer",
    "aside",
    "form",
    "noscript",
    "svg",
    "iframe",
    "button",
    "input",
    "select",
    "option",
    "template",
    "head",
}
_BLOCK_TAGS = {"p", "div", "section", "article", "br", "tr", "blockquote"}
_HEADINGS = {
    "h1": "# ",
    "h2": "## ",
    "h3": "### ",
    "h4": "#### ",
    "h5": "##### ",
    "h6": "###### ",
}
_WS_RE = re.compile(r"[ \t\u00A0]+")
_NL_RE = re.compile(r"\n{3,}")


class _HTMLExtractor(HTMLParser):
    """Stream HTML into markdown blocks + plain text + metadata + links."""

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.blocks: list[str] = []
        self._buf: list[str] = []
        self._skip_depth = 0
        self._in_title = False
        self.title: Optional[str] = None
        self.description: Optional[str] = None
        self.language: Optional[str] = None
        self.canonical: Optional[str] = None
        self.links: list[str] = []
        self._list_stack: list[str] = []
        self._pre_depth = 0
        self._heading: Optional[str] = None

    # -- helpers --
    def _flush(self, prefix: str = "") -> None:
        text = "".join(self._buf).strip()
        self._buf = []
        if text:
            self.blocks.append(prefix + text)

    # -- tag handling --
    def handle_starttag(self, tag, attrs):
        ad = dict(attrs)
        if tag == "html" and ad.get("lang") and not self.language:
            self.language = ad["lang"][:16]
        if tag == "meta":
            name = (ad.get("name") or ad.get("property") or "").lower()
            if name in ("description", "og:description") and not self.description:
                self.description = (ad.get("content") or "")[:1024] or None
            return
        if tag == "link" and (ad.get("rel") or "").lower() == "canonical":
            href = ad.get("href")
            if href:
                self.canonical = urljoin(self.base_url, href)
            return
        if tag == "title":
            self._in_title = True
            return
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "a":
            href = ad.get("href")
            if href:
                absu, _ = urldefrag(urljoin(self.base_url, href))
                self.links.append(absu)
            return
        if tag == "pre":
            self._flush()
            self._pre_depth += 1
            self.blocks.append("```")
            return
        if tag in _HEADINGS:
            self._flush()
            self._heading = _HEADINGS[tag]
            return
        if tag in ("ul", "ol"):
            self._flush()
            self._list_stack.append(tag)
            return
        if tag == "li":
            self._flush()
            marker = (
                "- " if (self._list_stack and self._list_stack[-1] == "ul") else "1. "
            )
            self._buf.append(marker)
            return
        if tag in ("strong", "b"):
            self._buf.append("**")
            return
        if tag in ("em", "i"):
            self._buf.append("*")
            return
        if tag == "code" and not self._pre_depth:
            self._buf.append("`")
            return
        if tag in _BLOCK_TAGS:
            self._flush()

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
            return
        if tag in _SKIP_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag == "pre":
            self._flush()
            self.blocks.append("```")
            if self._pre_depth:
                self._pre_depth -= 1
            return
        if tag in _HEADINGS:
            self._flush(prefix=self._heading or "")
            self._heading = None
            return
        if tag in ("ul", "ol"):
            if self._list_stack:
                self._list_stack.pop()
            return
        if tag == "li":
            self._flush()
            return
        if tag in ("strong", "b"):
            self._buf.append("**")
            return
        if tag in ("em", "i"):
            self._buf.append("*")
            return
        if tag == "code" and not self._pre_depth:
            self._buf.append("`")
            return
        if tag in _BLOCK_TAGS:
            self._flush()

    def handle_data(self, data):
        if self._in_title:
            if not self.title and data.strip():
                self.title = data.strip()[:512]
            return
        if self._skip_depth:
            return
        if self._pre_depth:
            self._buf.append(data)
        else:
            self._buf.append(data)

    def finish(self) -> None:
        self._flush(prefix=self._heading or "")


def html_to_markdown(html: str, base_url: str) -> dict:
    """Extract markdown + plain text + metadata + links from HTML."""
    ex = _HTMLExtractor(base_url)
    try:
        ex.feed(html)
        ex.finish()
    except Exception as e:  # noqa: BLE001 — never let a malformed page crash a crawl
        log.warning("html_parse_error url=%s err=%s", base_url, e)
    blocks = [b for b in ex.blocks if b.strip()]
    markdown = _NL_RE.sub("\n\n", "\n\n".join(blocks)).strip()
    # plain text = markdown minus the lightweight markers
    plain = re.sub(r"[#*`>]", "", markdown)
    plain = _WS_RE.sub(" ", plain).strip()
    return {
        "title": ex.title,
        "description": ex.description,
        "language": ex.language,
        "canonical": ex.canonical,
        "markdown": markdown,
        "text": plain,
        "links": ex.links,
    }


# ────────────────────────── classification ──────────────────────────

_CLASS_RULES = [
    (
        "documentation",
        ("/docs", "/documentation", "/api", "/reference", "/guide", "/sdk"),
    ),
    ("faq", ("/faq", "/faqs", "/help", "/support")),
    ("blog", ("/blog", "/news", "/article", "/post")),
    ("pricing", ("/pricing", "/plans")),
    ("legal", ("/privacy", "/terms", "/legal", "/cookie")),
    ("product", ("/product", "/features", "/solutions")),
    ("contact", ("/contact", "/about")),
]


def classify_url(url: str) -> Optional[str]:
    path = urlparse(url).path.lower()
    for label, needles in _CLASS_RULES:
        if any(n in path for n in needles):
            return label
    return None


__all__ = ["classify_url", "html_to_markdown"]
