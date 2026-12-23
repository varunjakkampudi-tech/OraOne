// Split from ../pages.tsx (UI batch B); behavior and exports preserved.
import { useState } from "react";
import { Search, Plus, ArrowRight, Globe, FileText, Upload, BookOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { demoKnowledgeSources, sampleMetrics } from "@/lib/oraone";
import { Notice } from "./shared";
import "../studio-core.css";

export function Knowledge({ pagePath }: { pagePath: string }) {
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [dialog, setDialog] = useState(false);
  const rows = demoKnowledgeSources;
  return (
    <>
      <Notice />
      <div className="knowledge-stats">
        <div>
          <BookOpen />
          <strong>{sampleMetrics.knowledgeSources}</strong>
          <span>Sample pages</span>
        </div>
        <div>
          <FileText />
          <strong>{sampleMetrics.knowledgeDocuments}</strong>
          <span>Sample documents shown</span>
        </div>
        <div>
          <Globe />
          <strong>{sampleMetrics.knowledgeWebsites}</strong>
          <span>Sample websites shown</span>
        </div>
      </div>
      <div className="toolbar">
        <label className="search-field">
          <Search />
          <input
            aria-label="Search knowledge sources"
            placeholder="Search knowledge sources"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <Button variant="outline" onClick={() => setDialog(true)}>
          <Plus />
          Add source
        </Button>
      </div>
      <div className="data-table knowledge-table">
        <div className="table-header">
          <span>Source name</span>
          <span>Type</span>
          <span>Content</span>
          <span>Status</span>
        </div>
        {rows
          .filter(
            (r) =>
              r.name.toLowerCase().includes(query.toLowerCase()) &&
              (!pagePath.endsWith("/websites") || r.type === "Website") &&
              (!pagePath.endsWith("/documents") || r.type === "Document"),
          )
          .map((r) => (
            <div className="table-row" key={r.name}>
              <span className="source-name">
                {r.type === "Website" ? <Globe /> : <FileText />}
                <span>
                  <strong>{r.name}</strong>
                  <small>{r.url}</small>
                </span>
              </span>
              <span>{r.type}</span>
              <span>{r.size}</span>
              <span className={`status-pill ${r.status === "Needs review" ? "planned" : ""}`}>
                {r.status}
              </span>
            </div>
          ))}
      </div>
      {selected.length > 0 && (
        <div className="review-notice">
          Selected for preview: {selected.join(", ")}. Files have not been uploaded or ingested.
        </div>
      )}
      <Dialog open={dialog} onOpenChange={setDialog}>
        <DialogContent>
          <DialogTitle>Add knowledge source</DialogTitle>
          <DialogDescription>
            Choose a file or review a website address. Ingestion requires a connected service.
          </DialogDescription>
          <div className="settings-form compact-form">
            <label>
              Website address
              <input
                type="url"
                placeholder="https://your-website.com"
                value={source}
                onChange={(e) => setSource(e.target.value)}
              />
            </label>
            <label className="upload-zone">
              <Upload />
              <strong>Choose documents</strong>
              <span>PDF, TXT or Markdown</span>
              <input
                type="file"
                multiple
                accept=".pdf,.txt,.md"
                onChange={(e) => setSelected(Array.from(e.target.files || []).map((f) => f.name))}
              />
            </label>
            <Button
              variant="outline"
              onClick={() => {
                if (source) setSelected([...selected, source]);
                setDialog(false);
              }}
            >
              Review selection
              <ArrowRight />
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
