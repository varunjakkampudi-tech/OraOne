"""Document processing: per-filetype text extraction."""

from __future__ import annotations

import csv
import io
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


log = logging.getLogger("app.doc_processing")


@dataclass
class ExtractedPage:
    """One logical "page" of source text. PDFs have real pages; for
    flat formats we synthesise a single page so the chunker sees a
    uniform input shape."""

    page: int
    text: str
    section: Optional[str] = None


def extract_text(
    filename: str, content_type: Optional[str], data: bytes
) -> list[ExtractedPage]:
    """Dispatch to the right parser based on filename / content type.

    Returns one or more ``ExtractedPage`` blocks. Raises
    ``ValueError`` if the file type isn't supported.
    """
    ext = Path(filename).suffix.lower().lstrip(".")
    ct = (content_type or "").lower()

    if ext == "pdf" or ct == "application/pdf":
        return _extract_pdf(data)
    if ext == "docx" or ct in (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ):
        return _extract_docx(data)
    if ext in ("xlsx", "xlsm") or ct in (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ):
        return _extract_xlsx(data)
    if ext == "pptx" or ct in (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ):
        return _extract_pptx(data)
    if ext == "json" or ct == "application/json":
        return _extract_json(data)
    if ext in ("html", "htm") or ct == "text/html":
        return _extract_html(data)
    if ext == "csv" or ct == "text/csv":
        return _extract_csv(data)
    if ext == "md" or ct == "text/markdown":
        return _extract_text(data, ext="md")
    if ext == "txt" or ct.startswith("text/"):
        return _extract_text(data, ext="txt")

    raise ValueError(
        f"Unsupported file type for chunking: filename={filename!r} content_type={content_type!r}"
    )


def _decode(data: bytes) -> str:
    # Try UTF-8 first, then latin-1 as a forgiving fallback — never raise.
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="replace")


def _extract_text(data: bytes, *, ext: str) -> list[ExtractedPage]:
    text = _decode(data)
    section = None
    if ext == "md":
        # Pick the first H1/H2 heading as the section label, if any.
        m = re.search(r"^#{1,2}\s+(.+?)\s*$", text, flags=re.MULTILINE)
        if m:
            section = m.group(1).strip()
    return [ExtractedPage(page=1, text=text, section=section)]


def _extract_csv(data: bytes) -> list[ExtractedPage]:
    """Flatten a CSV into a single text block: ``col1: val1 | col2: val2`` per row.

    This is dumb on purpose — the goal is "the file is now in the chunker"
    not "perfect tabular retrieval". A later phase can replace this with a
    proper table-aware embedding.
    """
    text = _decode(data)
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return [ExtractedPage(page=1, text="")]

    headers = rows[0]
    out_lines: list[str] = []
    for row in rows[1:]:
        parts = []
        for i, cell in enumerate(row):
            header = headers[i] if i < len(headers) else f"col{i + 1}"
            parts.append(f"{header}: {cell}")
        out_lines.append(" | ".join(parts))

    return [ExtractedPage(page=1, text="\n".join(out_lines), section="CSV rows")]


def _extract_pdf(data: bytes) -> list[ExtractedPage]:
    """Per-page PDF text extraction.

    ``pypdf`` is pure-Python and works on the kinds of PDFs we expect
    (digital, not scanned). Scanned PDFs would need OCR — out of scope
    for Phase 7 by design.
    """
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages: list[ExtractedPage] = []
    for i, p in enumerate(reader.pages, start=1):
        try:
            text = p.extract_text() or ""
        except Exception as e:  # malformed page — skip but keep going
            log.warning("pdf_extract page=%d failed: %s", i, e)
            text = ""
        pages.append(ExtractedPage(page=i, text=text))
    return pages


def _extract_docx(data: bytes) -> list[ExtractedPage]:
    """Paragraph-level DOCX extraction. We keep the running ``section``
    pointer at the most recent heading paragraph so each chunk inherits
    its enclosing section.
    """
    from docx import Document as DocxDocument  # python-docx

    doc = DocxDocument(io.BytesIO(data))
    blocks: list[str] = []
    sections: list[Optional[str]] = []
    current_section: Optional[str] = None

    for para in doc.paragraphs:
        text = (para.text or "").strip()
        if not text:
            continue
        style = (para.style.name or "").lower() if para.style else ""
        if "heading" in style or "title" in style:
            current_section = text
        blocks.append(text)
        sections.append(current_section)

    if not blocks:
        return [ExtractedPage(page=1, text="")]

    # DOCX has no real page concept here — emit one ExtractedPage with
    # all paragraphs joined and the *first* non-None section as the label.
    joined = "\n".join(blocks)
    label = next((s for s in sections if s), None)
    return [ExtractedPage(page=1, text=joined, section=label)]


def _extract_xlsx(data: bytes) -> list[ExtractedPage]:
    """One ExtractedPage per worksheet. Rows are flattened to
    ``cell | cell | cell`` lines so the chunker sees plain text."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    pages: list[ExtractedPage] = []
    for i, ws in enumerate(wb.worksheets, start=1):
        lines: list[str] = []
        for row in ws.iter_rows(values_only=True):
            cells = [str(c) for c in row if c is not None and str(c).strip()]
            if cells:
                lines.append(" | ".join(cells))
        if lines:
            pages.append(ExtractedPage(page=i, text="\n".join(lines), section=ws.title))
    wb.close()
    return pages or [ExtractedPage(page=1, text="")]


def _extract_pptx(data: bytes) -> list[ExtractedPage]:
    """One ExtractedPage per slide; concatenates all shape text frames."""
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    pages: list[ExtractedPage] = []
    for i, slide in enumerate(prs.slides, start=1):
        parts: list[str] = []
        title = None
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            text = "\n".join(p.text for p in shape.text_frame.paragraphs if p.text)
            if text.strip():
                parts.append(text)
                if title is None:
                    title = text.splitlines()[0][:120]
        if parts:
            pages.append(ExtractedPage(page=i, text="\n".join(parts), section=title))
    return pages or [ExtractedPage(page=1, text="")]


def _extract_json(data: bytes) -> list[ExtractedPage]:
    """Flatten JSON into ``path: value`` lines so nested config / API
    payloads become searchable text. Falls back to raw text on parse error."""
    import json as _json

    raw = _decode(data)
    try:
        obj = _json.loads(raw)
    except Exception:
        return [ExtractedPage(page=1, text=raw)]

    lines: list[str] = []

    def walk(node, prefix: str = "") -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{prefix}.{k}" if prefix else str(k))
        elif isinstance(node, list):
            for idx, v in enumerate(node):
                walk(v, f"{prefix}[{idx}]")
        else:
            lines.append(f"{prefix}: {node}")

    walk(obj)
    return [ExtractedPage(page=1, text="\n".join(lines), section="JSON")]


def _extract_html(data: bytes) -> list[ExtractedPage]:
    """Strip tags to plain text using the stdlib HTML parser (no external
    dependency). Script/style content is dropped; the <title> becomes the
    section label."""
    from html.parser import HTMLParser

    class _Stripper(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.parts: list[str] = []
            self.title: Optional[str] = None
            self._skip = 0
            self._in_title = False

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style"):
                self._skip += 1
            elif tag == "title":
                self._in_title = True
            elif tag in ("p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4"):
                self.parts.append("\n")

        def handle_endtag(self, tag):
            if tag in ("script", "style") and self._skip:
                self._skip -= 1
            elif tag == "title":
                self._in_title = False

        def handle_data(self, data):
            if self._skip:
                return
            text = data.strip()
            if not text:
                return
            if self._in_title and not self.title:
                self.title = text[:160]
            self.parts.append(text + " ")

    parser = _Stripper()
    parser.feed(_decode(data))
    return [ExtractedPage(page=1, text="".join(parser.parts), section=parser.title)]
