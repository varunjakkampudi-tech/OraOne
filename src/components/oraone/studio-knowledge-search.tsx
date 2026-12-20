import type { FormEvent } from "react";
import { Loader2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { KnowledgeHit } from "@/lib/api/knowledge";
import { Notice } from "./studio-ui";

// Search box over the processed documents, with matched passages.
export function KnowledgeSearch({
  query,
  searching,
  searchError,
  hits,
  onQueryChange,
  onRunSearch,
}: {
  query: string;
  searching: boolean;
  searchError: string;
  hits: { query: string; items: KnowledgeHit[] } | null;
  onQueryChange: (query: string) => void;
  onRunSearch: (event: FormEvent<HTMLFormElement>) => void;
}) {
  return (
    <section className="mt-10" aria-labelledby="kb-search-heading">
      <h2 id="kb-search-heading" className="text-xl font-semibold">
        Search knowledge
      </h2>
      <form onSubmit={onRunSearch} className="mt-3 flex flex-wrap gap-2">
        <label className="sr-only" htmlFor="kb-query">
          Search query
        </label>
        <input
          id="kb-query"
          className="min-w-0 flex-1 rounded-md border border-input bg-background px-3 py-2"
          placeholder="Ask a question your documents should answer"
          value={query}
          maxLength={500}
          onChange={(e) => onQueryChange(e.target.value)}
        />
        <Button type="submit" variant="outline" disabled={searching || !query.trim()}>
          {searching ? <Loader2 className="animate-spin" /> : <Search />}
          Search
        </Button>
      </form>
      {searchError && (
        <div className="mt-3">
          <Notice kind="error">{searchError}</Notice>
        </div>
      )}
      {hits && (
        <div className="mt-4">
          {hits.items.length === 0 ? (
            <p className="text-muted-foreground">
              No passages matched “{hits.query}”. Only ready documents in active knowledge bases are
              searched.
            </p>
          ) : (
            <ul className="grid gap-3" aria-label="Search results">
              {hits.items.map((hit, i) => (
                <li
                  key={`${hit.document_id ?? hit.website_page_id ?? "hit"}-${i}`}
                  className="rounded-lg border border-border bg-card p-4 shadow-sm"
                >
                  <span className="block text-sm font-medium">{hit.document}</span>
                  <p className="mt-1 whitespace-pre-wrap text-sm text-muted-foreground">
                    {hit.content}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
