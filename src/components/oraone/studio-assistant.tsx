import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { ArrowLeft, Loader2 } from "lucide-react";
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
} from "@/lib/api/studio";
import { listKnowledgeBases, type KnowledgeBase } from "@/lib/api/knowledge";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { Notice } from "./studio-ui";
import { StudioFrame } from "./studio-frame";
import { AssistantSettings } from "./studio-assistant-settings";
import {
  GREETING_LIMIT,
  INSTRUCTIONS_LIMIT,
  type AssistantDraft,
  type ModelOption,
} from "./studio-assistant-shared";
import { AssistantTestChat } from "./studio-assistant-test-chat";
import { PURPOSES, type ChatTurn } from "./studio-shared";
import { OraCore } from "./studio-core";

export { ASSISTANT_STATUSES, GREETING_LIMIT, INSTRUCTIONS_LIMIT } from "./studio-assistant-shared";

type AgentFull = Agent;
export function StudioAssistant({ id }: { id: string }) {
  const workspace = useStudioWorkspace();
  const navigate = useNavigate();
  const [agent, setAgent] = useState<AgentFull | null | undefined>(undefined);
  const [loadError, setLoadError] = useState("");
  const [draft, setDraft] = useState<AssistantDraft>({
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

  // Navigating to a different assistant must not keep the previous one's
  // settings, test conversation or notices on screen. Adjust during render.
  const [agentFor, setAgentFor] = useState(id);
  if (agentFor !== id) {
    setAgentFor(id);
    setAgent(undefined);
    setLoadError("");
    setSaved("");
    setSaveError("");
    setConfirmDelete(false);
    setConversationId(null);
    setMessages([]);
    setInput("");
    setChatError("");
  }

  useEffect(() => {
    let cancelled = false;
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
        <OraCore>
          <p className="flex items-center gap-2" role="status">
            <Loader2 className="animate-spin" aria-hidden="true" />
            Loading…
          </p>
        </OraCore>
      </StudioFrame>
    );
  if (agent === null)
    return (
      <StudioFrame>
        <OraCore>
          <Notice kind="error">
            {loadError || "This assistant doesn't exist or you don't have access to it."}
          </Notice>
          <Button asChild variant="outline" className="mt-4">
            <Link to="/studio/assistants">
              <ArrowLeft aria-hidden="true" />
              Back to assistants
            </Link>
          </Button>
        </OraCore>
      </StudioFrame>
    );

  return (
    <StudioFrame>
      <OraCore>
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
          <AssistantSettings
            agentName={agent.name}
            draft={draft}
            setDraft={setDraft}
            models={models}
            modelsError={modelsError}
            bases={bases}
            basesError={basesError}
            kbSelection={kbSelection}
            setKbSelection={setKbSelection}
            saved={saved}
            saveError={saveError}
            saving={saving}
            instructionsOver={instructionsOver}
            greetingOver={greetingOver}
            confirmDelete={confirmDelete}
            setConfirmDelete={setConfirmDelete}
            deleting={deleting}
            onSave={save}
            onSettingsChange={() => {
              if (saved) setSaved("Unsaved changes.");
            }}
            onRemove={remove}
          />
          <AssistantTestChat
            messages={messages}
            thinking={thinking}
            chatError={chatError}
            input={input}
            setInput={setInput}
            onSend={send}
            endRef={endRef}
          />
        </div>
      </OraCore>
    </StudioFrame>
  );
}
