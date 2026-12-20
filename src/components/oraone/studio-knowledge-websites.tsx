import type { FormEvent } from "react";
import { Globe, Loader2, Pause, Play, RefreshCw, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { KnowledgeBase } from "@/lib/api/knowledge";
import type { CrawlMode, WebsiteRecord } from "@/lib/api/websites";
import { when } from "@/lib/studio-helpers";
import { Loading, Notice } from "./studio-ui";

const WEBSITE_STATUS_LABELS: Record<string, string> = {
  pending: "Waiting to crawl",
  crawling: "Crawling…",
  ready: "Ready",
  failed: "Failed",
  paused: "Paused",
};

// Websites crawled into the selected folder: add form, crawl status and
// pause/resume/cancel/recrawl/delete actions.
export function KnowledgeWebsites({
  selected,
  websites,
  websitesError,
  siteUrl,
  crawlMode,
  addingSite,
  siteError,
  siteBusyId,
  siteConfirmId,
  onAddWebsite,
  onSiteUrlChange,
  onCrawlModeChange,
  onSiteAction,
  onConfirmDelete,
  onRemoveWebsite,
}: {
  selected: KnowledgeBase;
  websites: WebsiteRecord[] | null;
  websitesError: string;
  siteUrl: string;
  crawlMode: CrawlMode;
  addingSite: boolean;
  siteError: string;
  siteBusyId: string | null;
  siteConfirmId: string | null;
  onAddWebsite: (event: FormEvent<HTMLFormElement>) => void;
  onSiteUrlChange: (url: string) => void;
  onCrawlModeChange: (mode: CrawlMode) => void;
  onSiteAction: (site: WebsiteRecord, action: "crawl" | "pause" | "resume" | "cancel") => void;
  onConfirmDelete: (id: string | null) => void;
  onRemoveWebsite: (site: WebsiteRecord) => void;
}) {
  return (
    <section className="mt-10" aria-labelledby="kb-websites-heading">
      <h2 id="kb-websites-heading" className="text-xl font-semibold">
        Websites in {selected.name}
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Add your website address and OraOne reads its pages for you. Pages answer search only after
        the crawl finishes and shows Ready.
      </p>
      <form onSubmit={onAddWebsite} className="mt-3 flex flex-wrap items-end gap-3">
        <label className="grid min-w-0 flex-1 gap-1 text-sm sm:max-w-md">
          Website address
          <input
            type="url"
            className="rounded-md border border-input bg-background px-3 py-2"
            placeholder="https://example.com/help"
            value={siteUrl}
            maxLength={2048}
            onChange={(e) => onSiteUrlChange(e.target.value)}
            required
          />
        </label>
        <label className="grid gap-1 text-sm">
          Crawl
          <select
            className="rounded-md border border-input bg-background px-3 py-2"
            value={crawlMode}
            onChange={(e) => onCrawlModeChange(e.target.value as CrawlMode)}
          >
            <option value="single">This page only</option>
            <option value="entire">Whole site</option>
          </select>
        </label>
        <Button type="submit" disabled={addingSite || !siteUrl.trim()}>
          {addingSite ? <Loader2 className="animate-spin" /> : <Globe />}
          {addingSite ? "Adding…" : "Add website"}
        </Button>
      </form>
      {siteError && (
        <div className="mt-3">
          <Notice kind="error">{siteError}</Notice>
        </div>
      )}
      {websitesError && (
        <div className="mt-3">
          <Notice kind="error">{websitesError}</Notice>
        </div>
      )}
      <div className="mt-4">
        {websites === null && !websitesError ? (
          <Loading label="Loading websites…" />
        ) : websites && websites.length === 0 ? (
          <p className="text-muted-foreground">
            No websites yet. Add your website above and OraOne will read it for you.
          </p>
        ) : websites ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-border text-muted-foreground">
                  <th className="py-2 pr-4 font-medium">Website</th>
                  <th className="py-2 pr-4 font-medium">Status</th>
                  <th className="py-2 pr-4 font-medium">Pages</th>
                  <th className="py-2 pr-4 font-medium">Last crawled</th>
                  <th className="py-2 font-medium">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {websites.map((site) => {
                  const busy = siteBusyId === site.id;
                  const crawling = site.status === "crawling" || site.status === "pending";
                  return (
                    <tr key={site.id} className="border-b border-border align-top">
                      <td className="py-2 pr-4">
                        <span className="font-medium">{site.name}</span>
                        <span className="block break-all text-muted-foreground">
                          {site.base_url}
                        </span>
                        {site.error && (
                          <span className="block text-sm text-destructive">{site.error}</span>
                        )}
                      </td>
                      <td className="py-2 pr-4">
                        {WEBSITE_STATUS_LABELS[site.status] ?? site.status}
                      </td>
                      <td className="py-2 pr-4">{site.pages_count}</td>
                      <td className="py-2 pr-4">
                        {site.last_crawled_at ? when(site.last_crawled_at) : "Not yet"}
                      </td>
                      <td className="py-2 text-right">
                        {siteConfirmId === site.id ? (
                          <span className="inline-flex gap-2">
                            <Button
                              variant="destructive"
                              size="sm"
                              disabled={busy}
                              onClick={() => onRemoveWebsite(site)}
                            >
                              {busy ? "Deleting…" : "Confirm delete"}
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              disabled={busy}
                              onClick={() => onConfirmDelete(null)}
                            >
                              Cancel
                            </Button>
                          </span>
                        ) : (
                          <span className="inline-flex flex-wrap justify-end gap-2">
                            {crawling ? (
                              <>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  disabled={busy}
                                  onClick={() => onSiteAction(site, "pause")}
                                >
                                  <Pause />
                                  Pause
                                </Button>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  disabled={busy}
                                  onClick={() => onSiteAction(site, "cancel")}
                                >
                                  <X />
                                  Cancel crawl
                                </Button>
                              </>
                            ) : site.status === "paused" ? (
                              <Button
                                variant="outline"
                                size="sm"
                                disabled={busy}
                                onClick={() => onSiteAction(site, "resume")}
                              >
                                <Play />
                                Resume
                              </Button>
                            ) : (
                              <Button
                                variant="outline"
                                size="sm"
                                disabled={busy}
                                onClick={() => onSiteAction(site, "crawl")}
                              >
                                <RefreshCw />
                                {site.status === "failed" ? "Retry crawl" : "Recrawl"}
                              </Button>
                            )}
                            <Button
                              variant="outline"
                              size="sm"
                              disabled={busy}
                              aria-label={`Delete ${site.name}`}
                              onClick={() => onConfirmDelete(site.id)}
                            >
                              <Trash2 />
                              Delete
                            </Button>
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}
      </div>
    </section>
  );
}
