"""Document processing: normalisation and chunking."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import (
    Iterable,
    Optional,
)

from app.services.document_processing.extraction import ExtractedPage


# Chunking knobs from the spec
TARGET_CHUNK_CHARS = 800

CHUNK_OVERLAP_CHARS = 100

_WS_RE = re.compile(r"[ \t\u00A0]+")  # spaces, tabs, NBSP

_NL_RE = re.compile(r"\n{3,}")  # collapse 3+ newlines to 2


def normalize(text: str) -> str:
    """Whitespace normalisation that preserves paragraph breaks."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _WS_RE.sub(" ", text)
    text = _NL_RE.sub("\n\n", text)
    return text.strip()


# Heading regexes used to bias chunk boundaries (purely heuristic).
_MD_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)

_NUMBERED_HEADING_RE = re.compile(r"^\s*\d+(\.\d+)*\s+[A-Z][^\n]{2,80}$", re.MULTILINE)


@dataclass
class Chunk:
    """In-memory representation of one chunk before it's persisted."""

    index: int
    content: str
    metadata: dict


def _detect_section(text: str, fallback: Optional[str]) -> Optional[str]:
    """Best-effort: pick the most recent heading-looking line above ``text``."""
    for rx in (_MD_HEADING_RE, _NUMBERED_HEADING_RE):
        matches = list(rx.finditer(text))
        if matches:
            return matches[-1].group(0).lstrip("#").strip()
    return fallback


def chunk_pages(
    pages: Iterable[ExtractedPage],
    *,
    source_file: str,
    target_chars: int = TARGET_CHUNK_CHARS,
    overlap_chars: int = CHUNK_OVERLAP_CHARS,
) -> list[Chunk]:
    """Slide a window of ``target_chars`` with ``overlap_chars`` carry-over.

    Returns a flat list of ``Chunk`` objects ordered by appearance, with
    each chunk's metadata stamped with ``page`` / ``section`` /
    ``source_file``. Empty inputs return an empty list (callers can
    decide whether that's an error).
    """
    if target_chars <= 0:
        raise ValueError("target_chars must be positive")
    if overlap_chars < 0 or overlap_chars >= target_chars:
        raise ValueError("overlap_chars must satisfy 0 <= overlap < target_chars")

    chunks: list[Chunk] = []
    idx = 0
    stride = target_chars - overlap_chars

    for page in pages:
        text = normalize(page.text or "")
        if not text:
            continue

        # Walk the page text with the sliding window.
        i = 0
        page_section_fallback = page.section
        while i < len(text):
            end = min(i + target_chars, len(text))
            # Prefer to end on a paragraph break or sentence boundary
            # within the last 20% of the window — purely a quality hint.
            if end < len(text):
                tail = text[i:end]
                snap = max(
                    tail.rfind("\n\n"),
                    tail.rfind(". "),
                    tail.rfind("! "),
                    tail.rfind("? "),
                )
                soft_floor = int(target_chars * 0.8)
                if snap >= soft_floor:
                    end = i + snap + 1  # include the boundary char

            piece = text[i:end].strip()
            if piece:
                chunks.append(
                    Chunk(
                        index=idx,
                        content=piece,
                        metadata={
                            "page": page.page,
                            "section": _detect_section(piece, page_section_fallback),
                            "source_file": source_file,
                        },
                    )
                )
                idx += 1
            if end == len(text):
                break
            i += stride

    return chunks
