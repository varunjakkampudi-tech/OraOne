"""Sentence chunking for streamed voice replies.

The language model produces text deltas of unpredictable size. Speech
synthesis wants speakable units as early as possible: waiting for the whole
answer is the latency this module exists to remove, while sending raw deltas
makes the voice stutter over fragments. :class:`SentenceChunker` buffers
deltas and emits a chunk as soon as a sentence (or, for the first chunk, a
long enough clause) is complete.

Chunks are cleaned for speech: markdown noise and citation markers such as
``[1]`` are removed and whitespace is collapsed, matching what
:func:`app.services.voice.twiml.clip_answer` does for a finished answer.
"""

from __future__ import annotations

import re

_MARKDOWN_NOISE = re.compile(r"[*#`]")
_CITATION = re.compile(r"\[\d+(?:\s*,\s*\d+)*\]")
_WHITESPACE = re.compile(r"\s+")
# Words whose trailing period does not end a sentence.
_ABBREVIATIONS = {
    "mr",
    "mrs",
    "ms",
    "dr",
    "prof",
    "sr",
    "jr",
    "st",
    "vs",
    "etc",
    "e.g",
    "i.e",
    "approx",
    "fig",
    "no",
}
_SENTENCE_END_CHARS = ".!?"
_CLAUSE_CHARS = ",;:—–"


def clean_for_speech(text: str) -> str:
    """Strip markdown/citation noise and collapse whitespace for one chunk."""
    cleaned = _CITATION.sub("", _MARKDOWN_NOISE.sub("", text or ""))
    cleaned = _WHITESPACE.sub(" ", cleaned).strip()
    return re.sub(r" ([.!?,;:])", r"\1", cleaned)


class SentenceChunker:
    """Buffers streamed text deltas and emits speakable chunks.

    ``first_clause_min_chars`` lets the first chunk leave at a clause
    boundary (comma/semicolon) once it is long enough to sound natural, so
    first audio does not wait for a full first sentence. Later chunks wait
    for sentence ends. No chunk exceeds ``max_chunk_chars`` unless it is a
    single unbroken token.
    """

    def __init__(
        self,
        *,
        first_clause_min_chars: int = 40,
        max_chunk_chars: int = 220,
    ) -> None:
        self._first_clause_min = max(1, first_clause_min_chars)
        self._max_chunk = max(20, max_chunk_chars)
        self._buffer = ""
        self._emitted = 0

    @property
    def emitted(self) -> int:
        return self._emitted

    def feed(self, piece: str) -> list[str]:
        """Add one model delta; return any chunks that are now complete."""
        if piece:
            self._buffer += piece
        chunks: list[str] = []
        while True:
            cut = self._find_cut()
            if cut is None:
                break
            raw, self._buffer = self._buffer[:cut], self._buffer[cut:]
            cleaned = clean_for_speech(raw)
            if cleaned:
                chunks.append(cleaned)
                self._emitted += 1
        return chunks

    def flush(self) -> list[str]:
        """Return the remaining buffered text as a final chunk, if any."""
        cleaned = clean_for_speech(self._buffer)
        self._buffer = ""
        if not cleaned:
            return []
        self._emitted += 1
        return [cleaned]

    def _find_cut(self) -> int | None:
        """Index just past the next complete chunk in the buffer, or None."""
        buf = self._buffer
        # A complete sentence: end punctuation (plus closing quote/bracket)
        # followed by whitespace. Punctuation at the very end of the buffer
        # is not enough: the next delta may turn "3." into "3.5" or "Dr."
        # into a name, so it waits.
        for i, ch in enumerate(buf):
            if ch not in _SENTENCE_END_CHARS:
                continue
            if ch == "." and self._is_non_terminal_period(buf, i):
                continue
            j = i + 1
            while j < len(buf) and buf[j] in "\"')”’":
                j += 1
            if j < len(buf) and buf[j].isspace():
                return j
            if j < len(buf):
                continue
            return None  # may still become a sentence end; wait for more
        # First chunk only: a long clause may leave early for latency.
        if self._emitted == 0 and len(buf) >= self._first_clause_min:
            for i, ch in enumerate(buf):
                if ch in _CLAUSE_CHARS and i + 1 >= self._first_clause_min:
                    j = i + 1
                    if j < len(buf) and buf[j].isspace():
                        return j
                    if j >= len(buf):
                        return None
        # Overlong buffer with no boundary: split at the last word break so
        # synthesis never waits on a run-on answer.
        if len(buf) > self._max_chunk:
            cut = buf.rfind(" ", 0, self._max_chunk + 1)
            if cut > 0:
                return cut
        return None

    @staticmethod
    def _is_non_terminal_period(buf: str, i: int) -> bool:
        # Decimal point between digits: "3.5".
        if 0 < i < len(buf) - 1 and buf[i - 1].isdigit() and buf[i + 1].isdigit():
            return True
        # Ellipsis: only the final dot may end the sentence.
        if i + 1 < len(buf) and buf[i + 1] == ".":
            return True
        # Abbreviation or initial: "Dr. Smith", "J. R. R. Tolkien".
        start = i
        while start > 0 and (buf[start - 1].isalpha() or buf[start - 1] == "."):
            start -= 1
        word = buf[start:i].lower()
        return word in _ABBREVIATIONS or len(word) == 1
