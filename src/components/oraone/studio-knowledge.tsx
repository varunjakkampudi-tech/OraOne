import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { messageOf } from "@/lib/api/client";
import {
  KNOWLEDGE_POLL_INTERVAL_MS,
  createKnowledgeBase,
  deleteDocument,
  hasProcessingDocuments,
  listDocuments,
  listKnowledgeBases,
  searchKnowledge,
  updateKnowledgeBaseStatus,
  uploadDocument,
  type DocumentRecord,
  type KnowledgeBase,
  type KnowledgeBaseStatusValue,
  type KnowledgeHit,
} from "@/lib/api/knowledge";
import {
  cancelWebsiteCrawl,
  crawlWebsite,
  createWebsite,
  deleteWebsite,
  hasCrawlingWebsites,
  listWebsites,
  pauseWebsite,
  resumeWebsite,
  type CrawlMode,
  type WebsiteRecord,
} from "@/lib/api/websites";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { KnowledgeDocuments, MAX_UPLOAD_MB } from "./studio-knowledge-documents";
import { KnowledgeFolders, KnowledgeHeader } from "./studio-knowledge-overview";
import { KnowledgeSearch } from "./studio-knowledge-search";
import { KnowledgeWebsites } from "./studio-knowledge-websites";
import { OraCore } from "./studio-core";

// Live knowledge screen under /studio. Documents are listed per knowledge base;
// only processed documents answer search. Failures are shown as they are.
// State, loading/polling and every mutation live here; the rendered sections
// are split into studio-knowledge-overview/-documents/-websites/-search.

export function KnowledgePage() {
  const workspace = useStudioWorkspace();
  const [bases, setBases] = useState<KnowledgeBase[] | null>(null);
  const [basesError, setBasesError] = useState("");
  const [basesKey, setBasesKey] = useState(0);
  const [kbId, setKbId] = useState("");
  const [docs, setDocs] = useState<DocumentRecord[] | null>(null);
  const [docsTotal, setDocsTotal] = useState(0);
  const [docsError, setDocsError] = useState("");
  const [docsKey, setDocsKey] = useState(0);

  const [statusSaving, setStatusSaving] = useState(false);
  const [statusError, setStatusError] = useState("");

  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");

  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");

  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState("");

  const [websites, setWebsites] = useState<WebsiteRecord[] | null>(null);
  const [websitesError, setWebsitesError] = useState("");
  const [siteUrl, setSiteUrl] = useState("");
  const [crawlMode, setCrawlMode] = useState<CrawlMode>("single");
  const [addingSite, setAddingSite] = useState(false);
  const [siteError, setSiteError] = useState("");
  const [siteBusyId, setSiteBusyId] = useState<string | null>(null);
  const [siteConfirmId, setSiteConfirmId] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [hits, setHits] = useState<{ query: string; items: KnowledgeHit[] } | null>(null);

  // Knowledge bases belong to the workspace; pick the first one by default.
  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    listKnowledgeBases(workspace.id)
      .then(({ items }) => {
        if (cancelled) return;
        setBases(items);
        setBasesError("");
        setKbId((current) =>
          items.some((b) => b.id === current) ? current : (items[0]?.id ?? ""),
        );
      })
      .catch((err) => {
        if (!cancelled) setBasesError(messageOf(err, "Couldn't load your document folders."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, basesKey]);

  // Documents are loaded for the selected knowledge base only.
  useEffect(() => {
    if (!kbId) return;
    let cancelled = false;
    listDocuments(kbId)
      .then((res) => {
        if (cancelled) return;
        setDocs(res.items);
        setDocsTotal(res.total);
        setDocsError("");
      })
      .catch((err) => {
        if (!cancelled) setDocsError(messageOf(err, "Couldn't load documents."));
      });
    return () => {
      cancelled = true;
    };
  }, [kbId, docsKey]);

  // Websites crawled into the selected knowledge base.
  useEffect(() => {
    if (!kbId || !workspace.id) return;
    let cancelled = false;
    listWebsites(workspace.id, kbId)
      .then((res) => {
        if (cancelled) return;
        setWebsites(res.items);
        setWebsitesError("");
      })
      .catch((err) => {
        if (!cancelled) setWebsitesError(messageOf(err, "Couldn't load websites."));
      });
    return () => {
      cancelled = true;
    };
  }, [kbId, workspace.id, docsKey]);

  // While an upload is processing or a crawl is running, re-check on an
  // interval so statuses move to Ready/Failed without a manual refresh.
  // Polling stops as soon as everything reaches a final state, and a failed
  // poll keeps the last known state instead of blanking the screen.
  const polling =
    (docs !== null && hasProcessingDocuments(docs)) ||
    (websites !== null && hasCrawlingWebsites(websites));
  useEffect(() => {
    if (!polling || !kbId) return;
    // The interval is recreated when the folder or workspace changes, and
    // in-flight polls are dropped, so a late response for the previous
    // folder can never overwrite the folder now on screen.
    let cancelled = false;
    const workspaceId = workspace.id;
    const timer = setInterval(() => {
      if (document.hidden) return;
      listDocuments(kbId)
        .then((res) => {
          if (cancelled) return;
          setDocs(res.items);
          setDocsTotal(res.total);
        })
        .catch(() => undefined);
      if (workspaceId) {
        listWebsites(workspaceId, kbId)
          .then((res) => {
            if (!cancelled) setWebsites(res.items);
          })
          .catch(() => undefined);
      }
    }, KNOWLEDGE_POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [polling, kbId, workspace.id]);

  function selectBase(id: string) {
    setKbId(id);
    setDocs(null);
    setDocsError("");
    setWebsites(null);
    setWebsitesError("");
    setSiteError("");
    setSiteConfirmId(null);
    setConfirmId(null);
    setHits(null);
    setSearchError("");
  }

  async function changeStatus(status: KnowledgeBaseStatusValue) {
    if (!selected || status === selected.status) return;
    setStatusSaving(true);
    setStatusError("");
    try {
      const updated = await updateKnowledgeBaseStatus(selected.id, status);
      setBases(
        (rows) =>
          rows?.map((b) => (b.id === updated.id ? { ...b, status: updated.status } : b)) ?? rows,
      );
    } catch (err) {
      setStatusError(messageOf(err, "Couldn't change this folder's status."));
    } finally {
      setStatusSaving(false);
    }
  }

  async function createBase(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = newName.trim();
    if (!workspace.id || !name) return;
    setCreating(true);
    setCreateError("");
    try {
      const base = await createKnowledgeBase(workspace.id, { name });
      setNewName("");
      setShowCreate(false);
      setBases((rows) => [...(rows ?? []), base]);
      selectBase(base.id);
    } catch (err) {
      setCreateError(messageOf(err, "Couldn't create this folder."));
    } finally {
      setCreating(false);
    }
  }

  async function uploadFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || !kbId) return;
    if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
      setUploadError(`${file.name} is larger than ${MAX_UPLOAD_MB} MB.`);
      return;
    }
    setUploading(true);
    setUploadError("");
    try {
      const doc = await uploadDocument(kbId, file);
      setDocs((rows) => [doc, ...(rows ?? [])]);
      setDocsTotal((n) => n + 1);
      setBasesKey((k) => k + 1);
    } catch (err) {
      setUploadError(messageOf(err, "Couldn't upload this file."));
    } finally {
      setUploading(false);
    }
  }

  async function removeDocument(doc: DocumentRecord) {
    setDeletingId(doc.id);
    setDeleteError("");
    try {
      await deleteDocument(doc.id);
      setDocs((rows) => rows?.filter((r) => r.id !== doc.id) ?? rows);
      setDocsTotal((n) => Math.max(0, n - 1));
      setConfirmId(null);
      setBasesKey((k) => k + 1);
    } catch (err) {
      setDeleteError(messageOf(err, "Couldn't delete this document."));
    } finally {
      setDeletingId(null);
    }
  }

  async function addWebsite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const baseUrl = siteUrl.trim();
    if (!workspace.id || !kbId || !baseUrl) return;
    setAddingSite(true);
    setSiteError("");
    try {
      // Creating a website starts its first crawl; the row then shows the
      // real crawl status, refreshed by polling until it finishes.
      const site = await createWebsite(workspace.id, {
        knowledge_base_id: kbId,
        base_url: baseUrl,
        crawl_mode: crawlMode,
      });
      setSiteUrl("");
      setWebsites((rows) => [site, ...(rows ?? [])]);
    } catch (err) {
      setSiteError(messageOf(err, "Couldn't add this website."));
    } finally {
      setAddingSite(false);
    }
  }

  async function siteAction(site: WebsiteRecord, action: "crawl" | "pause" | "resume" | "cancel") {
    setSiteBusyId(site.id);
    setSiteError("");
    try {
      if (action === "crawl") {
        await crawlWebsite(site.id);
        setWebsites(
          (rows) =>
            rows?.map((r) => (r.id === site.id ? { ...r, status: "crawling", error: null } : r)) ??
            rows,
        );
      } else {
        const updated =
          action === "pause"
            ? await pauseWebsite(site.id)
            : action === "resume"
              ? await resumeWebsite(site.id)
              : await cancelWebsiteCrawl(site.id);
        setWebsites(
          (rows) => rows?.map((r) => (r.id === updated.id ? { ...r, ...updated } : r)) ?? rows,
        );
      }
    } catch (err) {
      setSiteError(messageOf(err, "That website action couldn't be completed."));
    } finally {
      setSiteBusyId(null);
    }
  }

  async function removeWebsite(site: WebsiteRecord) {
    setSiteBusyId(site.id);
    setSiteError("");
    try {
      await deleteWebsite(site.id);
      setWebsites((rows) => rows?.filter((r) => r.id !== site.id) ?? rows);
      setSiteConfirmId(null);
    } catch (err) {
      setSiteError(messageOf(err, "Couldn't delete this website."));
    } finally {
      setSiteBusyId(null);
    }
  }

  async function runSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const q = query.trim();
    if (!q) return;
    setSearching(true);
    setSearchError("");
    try {
      const res = await searchKnowledge(q, kbId || undefined);
      setHits({ query: res.query, items: res.hits });
    } catch (err) {
      setSearchError(messageOf(err, "Search couldn't be completed."));
      setHits(null);
    } finally {
      setSearching(false);
    }
  }

  const selected = bases?.find((b) => b.id === kbId) ?? null;
  const processed = docs?.filter((d) => d.status === "processed").length ?? 0;

  return (
    <StudioFrame>
      <OraCore>
        <KnowledgeHeader workspace={workspace} basesError={basesError} />

        {workspace.id && bases && (
          <>
            <KnowledgeFolders
              bases={bases}
              selected={selected}
              kbId={kbId}
              docsTotal={docsTotal}
              processed={processed}
              statusSaving={statusSaving}
              statusError={statusError}
              showCreate={showCreate}
              newName={newName}
              creating={creating}
              createError={createError}
              onSelectBase={selectBase}
              onChangeStatus={changeStatus}
              onToggleCreate={() => setShowCreate((v) => !v)}
              onCreateBase={createBase}
              onNewNameChange={setNewName}
            />

            {selected && (
              <section className="mt-5" aria-labelledby="kb-documents-heading">
                <KnowledgeDocuments
                  selected={selected}
                  docs={docs}
                  docsError={docsError}
                  uploadError={uploadError}
                  deleteError={deleteError}
                  uploading={uploading}
                  polling={polling}
                  confirmId={confirmId}
                  deletingId={deletingId}
                  onRefresh={() => setDocsKey((k) => k + 1)}
                  onUploadFile={uploadFile}
                  onConfirmDelete={setConfirmId}
                  onRemoveDocument={removeDocument}
                />
                <KnowledgeWebsites
                  selected={selected}
                  websites={websites}
                  websitesError={websitesError}
                  siteUrl={siteUrl}
                  crawlMode={crawlMode}
                  addingSite={addingSite}
                  siteError={siteError}
                  siteBusyId={siteBusyId}
                  siteConfirmId={siteConfirmId}
                  onAddWebsite={addWebsite}
                  onSiteUrlChange={setSiteUrl}
                  onCrawlModeChange={setCrawlMode}
                  onSiteAction={siteAction}
                  onConfirmDelete={setSiteConfirmId}
                  onRemoveWebsite={removeWebsite}
                />
                <KnowledgeSearch
                  query={query}
                  searching={searching}
                  searchError={searchError}
                  hits={hits}
                  onQueryChange={setQuery}
                  onRunSearch={runSearch}
                />
              </section>
            )}
          </>
        )}
      </OraCore>
    </StudioFrame>
  );
}
