import type { ChangeEvent } from "react";
import { Loader2, RefreshCw, Trash2, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { DocumentRecord, KnowledgeBase } from "@/lib/api/knowledge";
import { when } from "@/lib/studio-helpers";
import { Loading, Notice } from "./studio-ui";

const STATUS_LABELS: Record<string, string> = {
  pending: "Pending",
  processing: "Processing",
  processed: "Ready",
  failed: "Failed",
};

export const MAX_UPLOAD_MB = 25;

// Document list, upload control and delete confirmation for one folder.
// Rendered inside the folder <section> owned by KnowledgePage, ahead of the
// websites and search sections, exactly as before the split.
export function KnowledgeDocuments({
  selected,
  docs,
  docsError,
  uploadError,
  deleteError,
  uploading,
  polling,
  confirmId,
  deletingId,
  onRefresh,
  onUploadFile,
  onConfirmDelete,
  onRemoveDocument,
}: {
  selected: KnowledgeBase;
  docs: DocumentRecord[] | null;
  docsError: string;
  uploadError: string;
  deleteError: string;
  uploading: boolean;
  polling: boolean;
  confirmId: string | null;
  deletingId: string | null;
  onRefresh: () => void;
  onUploadFile: (event: ChangeEvent<HTMLInputElement>) => void;
  onConfirmDelete: (id: string | null) => void;
  onRemoveDocument: (doc: DocumentRecord) => void;
}) {
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="kb-documents-heading" className="text-xl font-semibold">
          Documents in {selected.name}
        </h2>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={onRefresh}
            disabled={docs === null && !docsError}
          >
            <RefreshCw />
            Refresh
          </Button>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-input px-3 py-2 text-sm hover:bg-accent focus-within:ring-2 focus-within:ring-ring focus-within:ring-offset-2">
            <Upload className="size-4" />
            {uploading ? "Uploading…" : "Upload document"}
            <input
              type="file"
              accept=".pdf,.docx,.txt,.md,.csv,.xlsx,.xlsm,.pptx,.json,.html,text/plain,text/markdown,text/csv,application/pdf,application/json,text/html"
              className="sr-only"
              disabled={uploading}
              onChange={onUploadFile}
              aria-label="Upload a document"
            />
          </label>
        </div>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">
        PDF, DOCX, TXT, Markdown, CSV, Excel, PowerPoint, JSON or HTML, up to {MAX_UPLOAD_MB} MB.
        {polling && (
          <span role="status" className="ml-2 inline-flex items-center gap-1">
            <Loader2 className="size-3 animate-spin" aria-hidden="true" />
            Processing in progress — this list updates automatically.
          </span>
        )}
      </p>

      {uploadError && (
        <div className="mt-3">
          <Notice kind="error">{uploadError}</Notice>
        </div>
      )}
      {deleteError && (
        <div className="mt-3">
          <Notice kind="error">{deleteError}</Notice>
        </div>
      )}
      {docsError && (
        <div className="mt-3">
          <Notice kind="error">{docsError}</Notice>
        </div>
      )}

      <div className="mt-4">
        {docs === null && !docsError ? (
          <Loading label="Loading documents…" />
        ) : docs && docs.length === 0 ? (
          <p className="text-muted-foreground">
            No documents yet. Upload your first file above — a price list or FAQ is a great start.
          </p>
        ) : docs ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-border text-muted-foreground">
                  <th className="py-2 pr-4 font-medium">Document</th>
                  <th className="py-2 pr-4 font-medium">Status</th>
                  <th className="hidden py-2 pr-4 font-medium sm:table-cell">Chunks</th>
                  <th className="hidden py-2 pr-4 font-medium sm:table-cell">Uploaded</th>
                  <th className="py-2 font-medium">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {docs.map((doc) => (
                  <tr key={doc.id} className="border-b border-border align-top">
                    <td className="py-2 pr-4">
                      <span className="font-medium [overflow-wrap:anywhere]">{doc.filename}</span>
                      {doc.processing_error && (
                        <span className="block text-sm text-destructive">
                          {doc.processing_error}
                        </span>
                      )}
                    </td>
                    <td className="py-2 pr-4 whitespace-nowrap">
                      {STATUS_LABELS[doc.status] ?? doc.status}
                    </td>
                    <td className="hidden py-2 pr-4 sm:table-cell">{doc.chunk_count}</td>
                    <td className="hidden py-2 pr-4 whitespace-nowrap sm:table-cell">
                      {when(doc.created_at)}
                    </td>
                    <td className="py-2 text-right">
                      {confirmId === doc.id ? (
                        <span className="inline-flex gap-2">
                          <Button
                            variant="destructive"
                            size="sm"
                            disabled={deletingId === doc.id}
                            onClick={() => onRemoveDocument(doc)}
                          >
                            {deletingId === doc.id ? "Deleting…" : "Confirm delete"}
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={deletingId === doc.id}
                            onClick={() => onConfirmDelete(null)}
                          >
                            Cancel
                          </Button>
                        </span>
                      ) : (
                        <Button
                          variant="outline"
                          size="sm"
                          aria-label={`Delete ${doc.filename}`}
                          onClick={() => onConfirmDelete(doc.id)}
                        >
                          <Trash2 />
                          Delete
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </div>
    </>
  );
}
