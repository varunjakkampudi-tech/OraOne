import type { Dispatch, FormEvent, SetStateAction } from "react";
import { Link } from "@tanstack/react-router";
import { Loader2, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { KnowledgeBase } from "@/lib/api/knowledge";
import {
  ASSISTANT_STATUSES,
  GREETING_LIMIT,
  INSTRUCTIONS_LIMIT,
  INPUT_CLASS,
  LANGUAGES,
  type AssistantDraft,
  type ModelOption,
} from "./studio-assistant-shared";
import { PURPOSES } from "./studio-shared";

export function AssistantSettings({
  agentName,
  draft,
  setDraft,
  models,
  modelsError,
  bases,
  basesError,
  kbSelection,
  setKbSelection,
  saved,
  saveError,
  saving,
  instructionsOver,
  greetingOver,
  confirmDelete,
  setConfirmDelete,
  deleting,
  onSave,
  onSettingsChange,
  onRemove,
}: {
  agentName: string;
  draft: AssistantDraft;
  setDraft: Dispatch<SetStateAction<AssistantDraft>>;
  models: ModelOption[] | null;
  modelsError: string;
  bases: KnowledgeBase[] | null;
  basesError: string;
  kbSelection: string[] | null;
  setKbSelection: Dispatch<SetStateAction<string[] | null>>;
  saved: string;
  saveError: string;
  saving: boolean;
  instructionsOver: boolean;
  greetingOver: boolean;
  confirmDelete: boolean;
  setConfirmDelete: (value: boolean) => void;
  deleting: boolean;
  onSave: (event: FormEvent) => void;
  onSettingsChange: () => void;
  onRemove: () => void;
}) {
  const modelKnown = models?.some((m) => m.id === draft.model);
  return (
    <form
      onSubmit={onSave}
      onChange={onSettingsChange}
      className="grid content-start gap-2 rounded-xl border border-border bg-card p-5 shadow-sm"
    >
      <h2 className="text-xl font-semibold">Assistant settings</h2>
      <label htmlFor="c-name" className="text-sm font-medium">
        Name
      </label>
      <input
        id="c-name"
        className={INPUT_CLASS}
        value={draft.name}
        maxLength={160}
        onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))}
      />
      <label htmlFor="c-purpose" className="text-sm font-medium">
        Purpose
      </label>
      <select
        id="c-purpose"
        className={INPUT_CLASS}
        value={draft.purpose}
        onChange={(e) => setDraft((d) => ({ ...d, purpose: e.target.value }))}
      >
        {PURPOSES.map((p) => (
          <option key={p}>{p}</option>
        ))}
      </select>
      <label htmlFor="c-status" className="text-sm font-medium">
        Status
      </label>
      <select
        id="c-status"
        className={INPUT_CLASS}
        value={draft.status}
        onChange={(e) => setDraft((d) => ({ ...d, status: e.target.value }))}
        aria-describedby="c-status-hint"
      >
        {ASSISTANT_STATUSES.map((s) => (
          <option key={s.value} value={s.value}>
            {s.label}
          </option>
        ))}
      </select>
      <p id="c-status-hint" className="text-sm text-muted-foreground">
        An assistant can go active only once it has instructions. If something is missing, the
        server explains what to add and nothing is changed.
      </p>
      <label htmlFor="c-model" className="text-sm font-medium">
        AI model
      </label>
      {models && models.length > 0 ? (
        <select
          id="c-model"
          className={INPUT_CLASS}
          value={draft.model}
          onChange={(e) => setDraft((d) => ({ ...d, model: e.target.value }))}
        >
          {!modelKnown && draft.model ? (
            <option value={draft.model}>{draft.model} (current)</option>
          ) : null}
          {models.map((m) => (
            <option key={m.id} value={m.id}>
              {m.label} · {m.vendor}
            </option>
          ))}
        </select>
      ) : (
        <>
          <input id="c-model" className={INPUT_CLASS} value={draft.model} readOnly />
          <p className="text-sm text-muted-foreground" role="status">
            {modelsError
              ? `${modelsError} The current model is shown and will not be changed.`
              : "Loading the models your plan can use…"}
          </p>
        </>
      )}
      <label htmlFor="c-language" className="text-sm font-medium">
        Language
      </label>
      <select
        id="c-language"
        className={INPUT_CLASS}
        value={draft.language}
        onChange={(e) => setDraft((d) => ({ ...d, language: e.target.value }))}
      >
        {!LANGUAGES.some((l) => l.value === draft.language) && (
          <option value={draft.language}>{draft.language} (current)</option>
        )}
        {LANGUAGES.map((l) => (
          <option key={l.value} value={l.value}>
            {l.label}
          </option>
        ))}
      </select>
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor="c-greeting" className="text-sm font-medium">
          Greeting
        </label>
        <span
          className={`text-xs ${greetingOver ? "font-semibold text-destructive" : "text-muted-foreground"}`}
          aria-hidden="true"
        >
          {draft.greeting.length}/{GREETING_LIMIT}
        </span>
      </div>
      <input
        id="c-greeting"
        className={INPUT_CLASS}
        value={draft.greeting}
        aria-invalid={greetingOver}
        aria-describedby="c-greeting-hint"
        onChange={(e) => setDraft((d) => ({ ...d, greeting: e.target.value }))}
        placeholder="Hi! How can I help you today?"
      />
      <p id="c-greeting-hint" className="text-sm text-muted-foreground">
        The first message visitors see. Leave empty for the default greeting.
      </p>
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor="c-ins" className="text-sm font-medium">
          Instructions
        </label>
        <span
          className={`text-xs ${instructionsOver ? "font-semibold text-destructive" : "text-muted-foreground"}`}
          aria-hidden="true"
        >
          {draft.instructions.length}/{INSTRUCTIONS_LIMIT}
        </span>
      </div>
      <textarea
        id="c-ins"
        rows={8}
        className={INPUT_CLASS}
        value={draft.instructions}
        aria-invalid={instructionsOver}
        aria-describedby="c-ins-hint"
        onChange={(e) => setDraft((d) => ({ ...d, instructions: e.target.value }))}
        placeholder="E.g. We sell handmade furniture. Be warm, keep answers short, and offer to connect people with our team for custom orders."
      />
      <p id="c-ins-hint" className="text-sm text-muted-foreground">
        {instructionsOver
          ? `Instructions are ${draft.instructions.length - INSTRUCTIONS_LIMIT} characters over the ${INSTRUCTIONS_LIMIT} limit. Shorten them to save.`
          : "What the assistant knows about your business and how it should reply."}
      </p>

      <fieldset className="mt-2 grid gap-2 rounded-lg border border-border p-4">
        <legend className="px-1 text-sm font-medium">Knowledge for this assistant</legend>
        {kbSelection === null ? (
          <p className="text-sm text-muted-foreground">
            This assistant currently answers from{" "}
            <strong className="text-foreground">all active knowledge</strong> in the workspace. Tick
            specific bases below to narrow it. Once narrowed, the choice is stored explicitly and
            new bases are not added automatically.
          </p>
        ) : (
          <div className="grid gap-2">
            <p className="text-sm text-muted-foreground">
              This assistant answers only from the ticked bases. Unticking everything turns
              knowledge answers off for it.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="justify-self-start"
              onClick={() => setKbSelection(null)}
            >
              Use all active knowledge instead
            </Button>
          </div>
        )}
        {basesError ? (
          <p className="text-sm text-destructive" role="alert">
            {basesError} The current knowledge choice will not be changed.
          </p>
        ) : bases === null ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground" role="status">
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            Loading knowledge bases…
          </p>
        ) : bases.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No knowledge bases in this workspace yet.{" "}
            <Link to="/studio/knowledge" className="font-medium underline">
              Add knowledge
            </Link>{" "}
            first, then assign it here.
          </p>
        ) : (
          bases.map((base) => {
            const checked = kbSelection !== null && kbSelection.includes(base.id);
            return (
              <label key={base.id} className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-1 size-4 shrink-0"
                  checked={checked}
                  onChange={(e) =>
                    setKbSelection((current) => {
                      const list = current ?? [];
                      return e.target.checked
                        ? [...list, base.id]
                        : list.filter((x) => x !== base.id);
                    })
                  }
                />
                <span>
                  <span className="font-medium">{base.name}</span>{" "}
                  <span className="text-muted-foreground">
                    · {base.status} · {base.document_count} document
                    {base.document_count === 1 ? "" : "s"}
                    {base.status !== "active" ? " · only active bases answer" : ""}
                  </span>
                </span>
              </label>
            );
          })
        )}
      </fieldset>

      <Button type="submit" disabled={saving || instructionsOver || greetingOver}>
        {saving ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
        Save changes
      </Button>
      {saved && (
        <p role="status" className="text-sm">
          {saved}
        </p>
      )}
      {saveError && (
        <p role="alert" className="text-sm font-medium text-destructive">
          {saveError}
        </p>
      )}

      <div className="mt-4 border-t border-border pt-4">
        <h3 className="text-base font-semibold">Delete assistant</h3>
        <p className="mt-1 text-sm text-muted-foreground">
          Deleting removes this assistant from the studio. Widgets using it stop answering. This
          needs an owner or admin role.
        </p>
        {confirmDelete ? (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">Delete “{agentName}”?</span>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={deleting}
              onClick={onRemove}
            >
              {deleting ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
              Yes, delete
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={deleting}
              onClick={() => setConfirmDelete(false)}
            >
              Keep assistant
            </Button>
          </div>
        ) : (
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="mt-3"
            onClick={() => setConfirmDelete(true)}
          >
            <Trash2 aria-hidden="true" />
            Delete assistant
          </Button>
        )}
      </div>
    </form>
  );
}
