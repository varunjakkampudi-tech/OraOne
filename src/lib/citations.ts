// Citations returned by the backend for grounded assistant answers.
//
// Playground: POST /conversations/{id}/messages returns `sources` (see
// SendMessageResult in lib/api/studio). Inbox: each stored message carries the
// same list in `metadata.sources` (ChatMessageOut.metadata). Widget chat
// returns a narrower `sources` shape (title/url/page/score). This module
// normalises all three so the UI renders one honest "Sources" list and never
// invents a citation the API did not return.

export type Citation = {
  /** Document or page title, when the backend provides one. */
  title: string | null;
  url: string | null;
  page: number | null;
  section: string | null;
  score: number | null;
};

function str(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}
function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** Normalise an unknown API value into citations; anything unusable is dropped. */
export function normalizeCitations(value: unknown): Citation[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const out: Citation[] = [];
  for (const item of value) {
    if (!item || typeof item !== "object") continue;
    const row = item as Record<string, unknown>;
    const citation: Citation = {
      // `document` is the legacy title key still returned by chat sources.
      title: str(row["title"]) ?? str(row["document"]),
      url: str(row["url"]),
      page: num(row["page"]),
      section: str(row["section"]),
      score: num(row["score"]),
    };
    if (!citation.title && !citation.url) continue;
    const key = [citation.title, citation.url, citation.page, citation.section].join("|");
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(citation);
  }
  return out;
}

/** Citations stored on an inbox/playground message (`metadata.sources`). */
export function citationsFromMetadata(metadata: unknown): Citation[] {
  if (!metadata || typeof metadata !== "object") return [];
  return normalizeCitations((metadata as Record<string, unknown>)["sources"]);
}

/** One-line label, e.g. "Refund policy · p. 3 · Returns". */
export function citationLabel(citation: Citation): string {
  const parts = [citation.title ?? citation.url ?? "Source"];
  if (citation.page !== null) parts.push(`p. ${citation.page}`);
  if (citation.section) parts.push(citation.section);
  return parts.join(" · ");
}
