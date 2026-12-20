import type { FormEvent } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  KNOWLEDGE_BASE_STATUSES,
  type KnowledgeBase,
  type KnowledgeBaseStatusValue,
} from "@/lib/api/knowledge";
import type { StudioWorkspaceState } from "@/lib/studio-workspace";
import { Loading, Notice } from "./studio-ui";

// Page heading and workspace/folder state notices for the knowledge screen.
export function KnowledgeHeader({
  workspace,
  basesError,
}: {
  workspace: StudioWorkspaceState;
  basesError: string;
}) {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Your documents</h1>
      <p className="mt-2 text-muted-foreground">
        Upload your price lists, policies and FAQs here. Your assistant answers visitors from these
        documents and shows where each answer came from. Next step: upload a file, then test your
        assistant.
      </p>

      {workspace.error && (
        <div className="mt-4">
          <Notice kind="error">{workspace.error}</Notice>
        </div>
      )}
      {workspace.loaded && !workspace.id && !workspace.error && (
        <p className="mt-6 text-muted-foreground">
          First create your business workspace, then add documents here.
        </p>
      )}
      {!workspace.loaded && !workspace.error && (
        <div className="mt-6">
          <Loading label="Loading your workspace…" />
        </div>
      )}
      {basesError && (
        <div className="mt-4">
          <Notice kind="error">{basesError}</Notice>
        </div>
      )}
    </>
  );
}

// Knowledge totals, folder picker/status and the create-folder form.
export function KnowledgeFolders({
  bases,
  selected,
  kbId,
  docsTotal,
  processed,
  statusSaving,
  statusError,
  showCreate,
  newName,
  creating,
  createError,
  onSelectBase,
  onChangeStatus,
  onToggleCreate,
  onCreateBase,
  onNewNameChange,
}: {
  bases: KnowledgeBase[];
  selected: KnowledgeBase | null;
  kbId: string;
  docsTotal: number;
  processed: number;
  statusSaving: boolean;
  statusError: string;
  showCreate: boolean;
  newName: string;
  creating: boolean;
  createError: string;
  onSelectBase: (id: string) => void;
  onChangeStatus: (status: KnowledgeBaseStatusValue) => void;
  onToggleCreate: () => void;
  onCreateBase: (event: FormEvent<HTMLFormElement>) => void;
  onNewNameChange: (name: string) => void;
}) {
  return (
    <>
      <dl className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label="Knowledge totals">
        {(
          [
            ["Document folders", bases.length],
            ["Documents", selected ? docsTotal : 0],
            ["Ready to use", processed],
          ] as const
        ).map(([label, value]) => (
          <div key={label} className="rounded-lg border border-border bg-card p-4 shadow-sm">
            <dt className="text-sm text-muted-foreground">{label}</dt>
            <dd className="mt-1 text-2xl font-semibold">{value}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-6 flex flex-wrap items-center gap-3">
        {bases.length > 0 && (
          <>
            <label htmlFor="kb-select" className="text-sm">
              Document folder
            </label>
            <select
              id="kb-select"
              className="max-w-full min-w-0 rounded-md border border-input bg-background px-3 py-2"
              value={kbId}
              onChange={(e) => onSelectBase(e.target.value)}
            >
              {bases.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
            {selected && (
              <>
                <label htmlFor="kb-status" className="text-sm">
                  Status
                </label>
                <select
                  id="kb-status"
                  className="max-w-full min-w-0 rounded-md border border-input bg-background px-3 py-2"
                  value={selected.status}
                  disabled={statusSaving}
                  onChange={(e) => onChangeStatus(e.target.value as KnowledgeBaseStatusValue)}
                >
                  {KNOWLEDGE_BASE_STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {s.charAt(0).toUpperCase() + s.slice(1)}
                    </option>
                  ))}
                </select>
              </>
            )}
          </>
        )}
        <Button variant="outline" size="sm" onClick={onToggleCreate}>
          <Plus />
          New folder
        </Button>
      </div>
      {selected && (
        <p className="mt-2 text-sm text-muted-foreground">
          Only folders marked Active are used by your assistant.
        </p>
      )}
      {statusError && (
        <div className="mt-3">
          <Notice kind="error">{statusError}</Notice>
        </div>
      )}

      {(showCreate || bases.length === 0) && (
        <form onSubmit={onCreateBase} className="mt-4 flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">
            Name
            <input
              className="max-w-full min-w-0 rounded-md border border-input bg-background px-3 py-2"
              value={newName}
              maxLength={160}
              placeholder="Help center"
              onChange={(e) => onNewNameChange(e.target.value)}
              required
            />
          </label>
          <Button type="submit" disabled={creating || !newName.trim()}>
            {creating ? "Creating…" : "Create folder"}
          </Button>
          {createError && (
            <div className="w-full">
              <Notice kind="error">{createError}</Notice>
            </div>
          )}
        </form>
      )}
    </>
  );
}
