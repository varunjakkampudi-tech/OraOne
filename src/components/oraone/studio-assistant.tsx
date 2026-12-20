import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { ArrowLeft, Loader2, Send, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError, messageOf } from "@/lib/api/client";
import { normalizeCitations } from "@/lib/citations";
import {
  createConversation,
  deleteAgent,
  getAgent,
  listAgentModels,
  sendMessage,
  updateAgent,
  type Agent,
  type AgentModelOption,
} from "@/lib/api/studio";
import { listKnowledgeBases, type KnowledgeBase } from "@/lib/api/knowledge";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { CitationList, Notice } from "./studio-ui";
import { StudioFrame } from "./studio-frame";
import {
  FALLBACK_REPLY_NOTICE,
  PURPOSES,
  toAssistant,
  toWorkspace,
  type Assistant,
  type ChatTurn,
  type Workspace,
} from "./studio-shared";

export const INSTRUCTIONS_LIMIT = 4000;
export const GREETING_LIMIT = 500;

export const ASSISTANT_STATUSES = [
  { value: "draft", label: "Draft — not answering visitors" },
  { value: "active", label: "Active — answering visitors" },
  { value: "paused", label: "Paused — temporarily off" },
  { value: "archived", label: "Archived" },
] as const;

const LANGUAGES = [
  { value: "en-US", label: "English (US)" },
  { value: "en-IN", label: "English (India)" },
  { value: "hi-IN", label: "Hindi (experimental)" },
  { value: "te-IN", label: "Telugu (experimental)" },
  { value: "ta-IN", label: "Tamil (experimental)" },
  { value: "kn-IN", label: "Kannada (experimental)" },
  { value: "ml-IN", label: "Malayalam (experimental)" },
  { value: "mr-IN", label: "Marathi (experimental)" },
  { value: "bn-IN", label: "Bengali (experimental)" },
] as const;

type AgentFull = Agent;

type ModelOption = AgentModelOption;

const INPUT_CLASS =
  "rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring";

export function StudioAssistant({ id }: { id: string }) {
  const workspace = useStudioWorkspace();
  const navigate = useNavigate();
  const [agent, setAgent] = useState<AgentFull | null | undefined>(undefined);
  const [loadError, setLoadError] = useState("");
  const [draft, setDraft] = useState({
    name: "",
    purpose: "",
    instructions: "",
    greeting: "",
    language: "en-US",
    model: "",
    status: "draft",
  });
  const [models, setModels] = useState<ModelOption[] | null>(null);
  const [modelsError, setModelsError] = useState("");
  const [bases, setBases] = useState<KnowledgeBase[] | null>(null);
  const [basesError, setBasesError] = useState("");
  // null = no explicit binding (all active knowledge). A list = explicit choice.
  const [kbSelection, setKbSelection] = useState<string[] | null>(null);
  const [saved, setSaved] = useState("");
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [thinking, setThinking] = useState(false);
  const [chatError, setChatError] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    setAgent(undefined);
    setLoadError("");
    getAgent(id)
      .then((found) => {
        if (cancelled) return;
        setAgent(found);
        setDraft({
          name: found.name,
          purpose: PURPOSES.includes(found.description ?? "")
            ? (found.description as string)
            : "Other",
          instructions: found.system_prompt ?? "",
          greeting: found.greeting ?? "",
          language: found.language || "en-US",
          model: found.model ?? "",
          status: found.status || "draft",
        });
        setKbSelection(found.knowledge_base_ids ?? null);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && (err.status === 404 || err.status === 403)) setAgent(null);
        else {
          setLoadError(messageOf(err, "Couldn't load this assistant."));
          setAgent(null);
        }
      });
    listAgentModels()
      .then((res) => {
        if (!cancelled) setModels(Array.isArray(res.models) ? res.models : []);
      })
      .catch((err) => {
        if (!cancelled) setModelsError(messageOf(err, "The model list couldn't be loaded."));
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    listKnowledgeBases(workspace.id)
      .then(({ items }) => {
        if (!cancelled) setBases(items);
      })
      .catch((err) => {
        if (!cancelled) setBasesError(messageOf(err, "Knowledge bases couldn't be loaded."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest" });
  }, [messages, thinking]);

  const instructionsOver = draft.instructions.length > INSTRUCTIONS_LIMIT;
  const greetingOver = draft.greeting.length > GREETING_LIMIT;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaved("");
    setSaveError("");
    if (draft.name.trim().length < 2) {
      setSaveError("Name needs at least 2 characters.");
      return;
    }
    if (instructionsOver || greetingOver) {
      setSaveError("Shorten the highlighted text before saving. Nothing was saved.");
      return;
    }
    setSaving(true);
    try {
      const updated = await updateAgent(
        id,
        {
          name: draft.name.trim(),
          description: draft.purpose,
          system_prompt: draft.instructions,
          greeting: draft.greeting.trim(),
          language: draft.language,
          status: draft.status,
          ...(draft.model ? { model: draft.model } : {}),
          // A list (even empty) is an explicit binding; null restores
          // "all active knowledge".
          knowledge_base_ids: kbSelection,
        },
        workspace.id ?? undefined,
      );
      setAgent(updated);
      setKbSelection(updated.knowledge_base_ids ?? null);
      setSaved("Saved.");
    } catch (err) {
      setSaveError(messageOf(err, "Couldn't save. Please try again."));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    setDeleting(true);
    setSaveError("");
    try {
      await deleteAgent(id);
      navigate({ to: "/studio/assistants", replace: true });
    } catch (err) {
      setSaveError(messageOf(err, "Couldn't delete this assistant. It has not been deleted."));
      setDeleting(false);
      setConfirmDelete(false);
    }
  }

  async function send(e: React.FormEvent) {
    e.preventDefault();
    const text = input.trim();
    if (!text || thinking) return;
    setMessages((m) => [...m, { role: "user", content: text }]);
    setInput("");
    setThinking(true);
    setChatError("");
    try {
      let convId = conversationId;
      if (!convId) {
        const conversation = await createConversation(id, "Playground");
        convId = conversation.id;
        setConversationId(convId);
      }
      const result = await sendMessage(convId, text);
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          content: result.assistant_message.content,
          generated: result.generated !== false,
          citations: normalizeCitations(result.sources),
        },
      ]);
    } catch (err) {
      setChatError(messageOf(err, "Something went wrong. Please try again."));
    } finally {
      setThinking(false);
    }
  }

  if (agent === undefined)
    return (
      <StudioFrame>
        <p className="flex items-center gap-2" role="status">
          <Loader2 className="animate-spin" aria-hidden="true" />
          Loading…
        </p>
      </StudioFrame>
    );
  if (agent === null)
    return (
      <StudioFrame>
        <Notice kind="error">
          {loadError || "This assistant doesn't exist or you don't have access to it."}
        </Notice>
        <Button asChild variant="outline" className="mt-4">
          <Link to="/studio/assistants">
            <ArrowLeft aria-hidden="true" />
            Back to assistants
          </Link>
        </Button>
      </StudioFrame>
    );

  const modelKnown = models?.some((m) => m.id === draft.model);
  return (
    <StudioFrame>
      <Link
        to="/studio/assistants"
        className="inline-flex items-center gap-1 rounded-md text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        Back to assistants
      </Link>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-4">
        <h1 className="min-w-0 break-words text-2xl font-semibold tracking-tight sm:text-3xl">
          {agent.name}
        </h1>
        <Button asChild className="w-full sm:w-auto">
          <Link to="/studio/assistants/$id/install" params={{ id }}>
            Add to website
          </Link>
        </Button>
      </div>
      <p className="mt-1 text-muted-foreground">
        Set how it replies, then test real answers before visitors see them.
        {workspace.name ? (
          <>
            {" "}
            Workspace: <strong className="text-foreground">{workspace.name}</strong>.
          </>
        ) : null}
      </p>
      <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
        <form
          onSubmit={save}
          onChange={() => {
            if (saved) setSaved("Unsaved changes.");
          }}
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
                <strong className="text-foreground">all active knowledge</strong> in the workspace.
                Tick specific bases below to narrow it. Once narrowed, the choice is stored
                explicitly and new bases are not added automatically.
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
                <span className="text-sm font-medium">Delete “{agent.name}”?</span>
                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  disabled={deleting}
                  onClick={remove}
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
        <section
          className="flex min-h-[28rem] flex-col rounded-xl border border-border bg-card p-5 shadow-sm"
          aria-label="Test your assistant"
        >
          <h2 className="text-xl font-semibold">Test your assistant</h2>
          <p className="text-sm text-muted-foreground">
            Uses your saved settings. Save changes before testing.
          </p>
          <div className="mt-3 flex-1 space-y-3 overflow-y-auto" aria-live="polite">
            {messages.length === 0 && (
              <p className="text-sm text-muted-foreground">Ask something a customer might ask.</p>
            )}
            {messages.map((m, i) => (
              <div
                key={i}
                className={`max-w-[85%] whitespace-pre-wrap rounded-lg px-3 py-2 ${m.role === "user" ? "ml-auto bg-primary text-primary-foreground" : "bg-muted"}`}
              >
                {m.content}
                {m.generated === false && (
                  <p className="mt-1 text-xs text-muted-foreground">{FALLBACK_REPLY_NOTICE}</p>
                )}
                {m.citations && <CitationList citations={m.citations} />}
              </div>
            ))}
            {thinking && (
              <p className="flex items-center gap-2 text-sm" role="status">
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                Thinking…
              </p>
            )}
            <div ref={endRef} />
          </div>
          {chatError && <Notice kind="error">{chatError}</Notice>}
          <form onSubmit={send} className="mt-3 flex gap-2">
            <label htmlFor="chat-in" className="sr-only">
              Message
            </label>
            <input
              id="chat-in"
              className={`${INPUT_CLASS} min-w-0 flex-1`}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Type a message"
            />
            <Button type="submit" disabled={thinking || !input.trim()} aria-label="Send">
              <Send aria-hidden="true" />
            </Button>
          </form>
        </section>
      </div>
    </StudioFrame>
  );
}
