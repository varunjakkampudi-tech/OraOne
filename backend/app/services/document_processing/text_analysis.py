"""Document processing: checksum, summary and questions."""

from __future__ import annotations

import re

from app.services.document_processing.extraction import ExtractedPage
from app.services.document_processing.chunking import normalize


_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]{2,}")

_STOPWORDS = {
    "the",
    "and",
    "for",
    "are",
    "but",
    "not",
    "you",
    "all",
    "any",
    "can",
    "her",
    "was",
    "one",
    "our",
    "out",
    "day",
    "get",
    "has",
    "him",
    "his",
    "how",
    "man",
    "new",
    "now",
    "old",
    "see",
    "two",
    "way",
    "who",
    "boy",
    "did",
    "its",
    "let",
    "put",
    "say",
    "she",
    "too",
    "use",
    "this",
    "that",
    "with",
    "from",
    "they",
    "have",
    "will",
    "your",
    "what",
    "when",
    "which",
    "their",
    "there",
    "would",
    "about",
    "into",
    "than",
    "then",
    "them",
    "these",
    "those",
    "been",
    "were",
    "also",
    "such",
    "each",
    "more",
    "most",
    "some",
    "other",
    "only",
    "over",
}


def compute_checksum(data: bytes) -> str:
    """SHA-256 hex digest of the raw bytes — drives duplicate detection."""
    import hashlib

    return hashlib.sha256(data).hexdigest()


def summarize_text(text: str, *, max_chars: int = 600) -> str:
    """Deterministic extractive summary: the leading sentences trimmed to
    ``max_chars``. Always available (no AI dependency) so processing never
    blocks on a provider outage."""
    clean = normalize(text)
    if not clean:
        return ""
    out: list[str] = []
    total = 0
    for sentence in _SENT_SPLIT_RE.split(clean.replace("\n", " ")):
        s = sentence.strip()
        if not s:
            continue
        if total + len(s) > max_chars and out:
            break
        out.append(s)
        total += len(s) + 1
    summary = " ".join(out).strip()
    if len(summary) > max_chars:
        summary = summary[:max_chars].rsplit(" ", 1)[0] + "…"
    return summary


def derive_questions(text: str, pages: list[ExtractedPage]) -> list[str]:
    """Generate a few suggested questions from section headings + top
    keywords. Deterministic, so it degrades gracefully without AI."""
    questions: list[str] = []
    seen: set[str] = set()

    # 1) Section headings → "What does <section> cover?"
    for p in pages:
        if p.section:
            label = p.section.strip().rstrip(":")[:80]
            key = label.lower()
            if label and key not in seen:
                seen.add(key)
                questions.append(f"What does the section on “{label}” cover?")
        if len(questions) >= 3:
            break

    # 2) Top keywords → generic prompts.
    if len(questions) < 3:
        counts: dict[str, int] = {}
        for w in _WORD_RE.findall(text.lower()):
            if w in _STOPWORDS:
                continue
            counts[w] = counts.get(w, 0) + 1
        top = [
            w for w, _ in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:6]
        ]
        for w in top:
            if len(questions) >= 3:
                break
            if w not in seen:
                seen.add(w)
                questions.append(f"What does this document say about {w}?")

    if not questions:
        questions = ["What is this document about?", "Summarize the key points."]
    return questions[:4]
