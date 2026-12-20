"""Document processing (Phase 7).

Two layers:

1. **Pure functions** — extract text per filetype + chunk it with overlap.
   Easy to unit-test, no IO unless you give them bytes.
2. **Pipeline orchestrator** — loads bytes from storage, runs the parser
   + chunker, persists chunks, flips ``documents.status`` and writes
   processing telemetry.

Supported file types:

* PDF  (``application/pdf``, ``*.pdf``)
* DOCX (``*.docx``)
* TXT  (``text/plain``, ``*.txt``)
* MD   (``*.md``, ``text/markdown``)
* CSV  (``*.csv``)

Phase 9: after chunking, each chunk is embedded (Amazon Titan v2 or the
hashing fallback) and the vector is stored in ``document_chunks.embedding``
so the RAG retriever can do cosine-similarity search. The
``DocumentChunk.metadata`` JSONB stores citation hints (page number,
section heading, source file).

Implementation lives in this package's modules (extraction, chunking, text_analysis, pipeline);
this package re-exports every name the former single module defined
so existing imports keep working.
"""

from __future__ import annotations

from app.services.document_processing.extraction import (
    log,
    ExtractedPage,
    extract_text,
    _decode,
    _extract_text,
    _extract_csv,
    _extract_pdf,
    _extract_docx,
    _extract_xlsx,
    _extract_pptx,
    _extract_json,
    _extract_html,
)
from app.services.document_processing.chunking import (
    TARGET_CHUNK_CHARS,
    CHUNK_OVERLAP_CHARS,
    _WS_RE,
    _NL_RE,
    normalize,
    _MD_HEADING_RE,
    _NUMBERED_HEADING_RE,
    Chunk,
    _detect_section,
    chunk_pages,
)
from app.services.document_processing.text_analysis import (
    _SENT_SPLIT_RE,
    _WORD_RE,
    _STOPWORDS,
    compute_checksum,
    summarize_text,
    derive_questions,
)
from app.services.document_processing.pipeline import (
    _embed_chunks,
    process_document,
    _run_pipeline,
)

__all__ = [
    "log",
    "TARGET_CHUNK_CHARS",
    "CHUNK_OVERLAP_CHARS",
    "ExtractedPage",
    "extract_text",
    "_decode",
    "_extract_text",
    "_extract_csv",
    "_extract_pdf",
    "_extract_docx",
    "_extract_xlsx",
    "_extract_pptx",
    "_extract_json",
    "_extract_html",
    "_WS_RE",
    "_NL_RE",
    "normalize",
    "_MD_HEADING_RE",
    "_NUMBERED_HEADING_RE",
    "Chunk",
    "_detect_section",
    "chunk_pages",
    "_embed_chunks",
    "_SENT_SPLIT_RE",
    "_WORD_RE",
    "_STOPWORDS",
    "compute_checksum",
    "summarize_text",
    "derive_questions",
    "process_document",
    "_run_pipeline",
]
