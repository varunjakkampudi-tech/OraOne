import { apiRequest } from "./client";

// Websites are crawled into a knowledge base (backend/app/api/websites).
// Listing and creating are scoped to the workspace (X-Project-Id); the
// per-website actions are scoped to the organization only. A crawl runs in
// the background, so status moves pending -> crawling -> ready/failed and
// the UI polls while it is in flight instead of claiming success early.

export type WebsiteStatus = "pending" | "crawling" | "ready" | "failed" | "paused";

export type WebsiteRecord = {
  id: string;
  organization_id: string;
  knowledge_base_id: string;
  name: string;
  base_url: string;
  status: WebsiteStatus | string;
  crawl_mode: string;
  pages_count: number;
  last_crawled_at: string | null;
  next_crawl_at: string | null;
  error: string | null;
  created_at: string;
  updated_at: string;
};

export type WebsiteList = {
  items: WebsiteRecord[];
  total: number;
  limit: number;
  offset: number;
};

export type CrawlMode = "single" | "entire";

export function listWebsites(projectId: string, knowledgeBaseId: string) {
  const params = new URLSearchParams({
    knowledge_base_id: knowledgeBaseId,
    limit: "100",
  });
  return apiRequest<WebsiteList>(`/websites?${params.toString()}`, { projectId });
}

/** Registers the website and starts its first crawl immediately. */
export function createWebsite(
  projectId: string,
  input: { knowledge_base_id: string; base_url: string; crawl_mode: CrawlMode },
) {
  return apiRequest<WebsiteRecord>("/websites", {
    method: "POST",
    body: input,
    projectId,
  });
}

/** Starts a new crawl; the backend answers 409 while one is already running. */
export function crawlWebsite(websiteId: string) {
  return apiRequest<unknown>(`/websites/${websiteId}/crawl`, { method: "POST", body: {} });
}

export function pauseWebsite(websiteId: string) {
  return apiRequest<WebsiteRecord>(`/websites/${websiteId}/pause`, {
    method: "POST",
    body: {},
  });
}

export function resumeWebsite(websiteId: string) {
  return apiRequest<WebsiteRecord>(`/websites/${websiteId}/resume`, {
    method: "POST",
    body: {},
  });
}

export function cancelWebsiteCrawl(websiteId: string) {
  return apiRequest<WebsiteRecord>(`/websites/${websiteId}/cancel`, {
    method: "POST",
    body: {},
  });
}

export function deleteWebsite(websiteId: string) {
  return apiRequest<void>(`/websites/${websiteId}`, { method: "DELETE" });
}

/** True while a crawl may still change state, so the UI should keep polling. */
export function hasCrawlingWebsites(websites: readonly { status: string }[]): boolean {
  return websites.some((w) => w.status === "pending" || w.status === "crawling");
}
