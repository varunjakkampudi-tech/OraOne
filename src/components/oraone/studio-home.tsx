import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { Bot, Loader2, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import {
  createAgent,
  createProject,
  listAgents,
  listProjects,
  updateProjectSettings,
} from "@/lib/api/studio";
import {
  refreshStudioWorkspaces,
  selectStudioWorkspace,
  useStudioWorkspace,
} from "@/lib/studio-workspace";
import { EmptyState, ErrorNotice, PageHeader } from "./studio-ui";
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

export function StudioHome() {
  const shared = useStudioWorkspace();
  const [showNewAssistant, setShowNewAssistant] = useState(false);
  const [workspaces, setWorkspaces] = useState<Workspace[] | null>(null);
  const [assistants, setAssistants] = useState<Assistant[]>([]);
  const [error, setError] = useState("");
  const [wsName, setWsName] = useState("");
  const [wsSite, setWsSite] = useState("");
  const [aName, setAName] = useState("");
  const [aPurpose, setAPurpose] = useState(PURPOSES[0]!);
  const [busy, setBusy] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const navigate = useNavigate();
  const selected = shared.id ?? "";

  const load = useCallback(async () => {
    try {
      const { items } = await listProjects();
      setWorkspaces(items.map(toWorkspace));
    } catch (e) {
      setError(messageOf(e, "Couldn't load your workspaces."));
      setWorkspaces([]);
    }
  }, []);
  useEffect(() => {
    let cancelled = false;
    listProjects()
      .then(({ items }) => {
        if (!cancelled) setWorkspaces(items.map(toWorkspace));
      })
      .catch((e) => {
        if (cancelled) return;
        setError(messageOf(e, "Couldn't load your workspaces."));
        setWorkspaces([]);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    listAgents(selected)
      .then(({ items }) => {
        if (!cancelled) setAssistants(items.map(toAssistant));
      })
      .catch((e) => {
        if (!cancelled) setError(messageOf(e, "Couldn't load assistants."));
      });
    return () => {
      cancelled = true;
    };
  }, [selected, reloadKey]);

  const retry = () => {
    setError("");
    refreshStudioWorkspaces();
    setReloadKey((k) => k + 1);
  };

  async function createWorkspace(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (wsName.trim().length < 2) {
      setError("Workspace name needs at least 2 characters.");
      return;
    }
    setBusy(true);
    try {
      const created = await createProject({ name: wsName.trim() });
      if (wsSite.trim()) await updateProjectSettings(created.id, { website: wsSite.trim() });
      setWsName("");
      setWsSite("");
      refreshStudioWorkspaces(created.id);
      await load();
    } catch (err) {
      setError(messageOf(err, "Couldn't create the workspace. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  async function createAssistant(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (aName.trim().length < 2) {
      setError("Assistant name needs at least 2 characters.");
      return;
    }
    setBusy(true);
    try {
      const agent = await createAgent(selected, {
        name: aName.trim(),
        type: "chat",
        description: aPurpose,
      });
      navigate({ to: "/studio/assistants/$id", params: { id: agent.id } });
    } catch (err) {
      setError(messageOf(err, "Couldn't create the assistant. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  // With no workspace selected there are no assistants to show, whatever a
  // previous selection loaded.
  const visibleAssistants = selected ? assistants : [];
  const current = workspaces?.find((w) => w.id === selected);
  const live = workspaces !== null && workspaces.length > 0 && error === "";
  return (
    <StudioFrame>
      <PageHeader
        title="Your assistants"
        description="Create an assistant, teach it from your content and add it to your website. Everything is saved to your account."
        live={live}
      />
      {error && (
        <div className="mt-4">
          <ErrorNotice message={`${error} Check your connection and try again.`} onRetry={retry} />
        </div>
      )}
      <ol
        aria-label="Three steps to go live"
        className="mt-6 grid gap-3 rounded-xl border border-border bg-card p-5 shadow-sm sm:grid-cols-3"
      >
        {[
          {
            step: "1. Create your assistant",
            text: "Give it a name and tell it what your business does.",
            to: "/studio/assistants" as const,
          },
          {
            step: "2. Add your documents",
            text: "Upload price lists, policies or FAQs. Answers cite them.",
            to: "/studio/knowledge" as const,
          },
          {
            step: "3. Add it to your website",
            text: "Copy one line of code. Visitors chat, you get the leads.",
            to: "/studio/getting-started" as const,
          },
        ].map((item) => (
          <li key={item.step}>
            <Link
              to={item.to}
              className="block rounded-lg p-2 outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
            >
              <strong className="block text-base">{item.step}</strong>
              <span className="mt-1 block text-sm text-muted-foreground">{item.text}</span>
            </Link>
          </li>
        ))}
      </ol>
      {workspaces === null ? (
        <p className="mt-8 flex items-center gap-2 text-muted-foreground" role="status">
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          Loading your assistants…
        </p>
      ) : (
        <div className="mt-8 grid gap-8">
          <section aria-labelledby="assistants-heading" className="grid gap-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 id="assistants-heading" className="text-xl font-semibold">
                {current ? `Assistants in ${current.name}` : "Assistants"}
              </h2>
              {current && (
                <Button
                  className="w-full sm:w-auto"
                  onClick={() => setShowNewAssistant((open) => !open)}
                  aria-expanded={showNewAssistant}
                  aria-controls="new-assistant-form"
                >
                  <Plus aria-hidden="true" />
                  New assistant
                </Button>
              )}
            </div>
            {!current ? (
              <EmptyState title="No workspace yet.">
                Open Workspaces below and add one. It holds your assistants and their leads.
              </EmptyState>
            ) : visibleAssistants.length === 0 ? (
              <EmptyState
                title="No assistants yet."
                action={
                  <Button
                    onClick={() => setShowNewAssistant(true)}
                    aria-controls="new-assistant-form"
                  >
                    <Plus aria-hidden="true" />
                    Create your first assistant
                  </Button>
                }
              >
                Create one to start answering visitors on your website.
              </EmptyState>
            ) : (
              <ul className="grid gap-3 md:grid-cols-2">
                {visibleAssistants.map((a) => (
                  <li key={a.id}>
                    <Link
                      to="/studio/assistants/$id"
                      params={{ id: a.id }}
                      className="flex h-full items-center gap-4 rounded-xl border border-border bg-card p-4 outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring shadow-sm"
                    >
                      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-accent">
                        <Bot className="size-5" aria-hidden="true" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <strong className="block truncate text-base">{a.name}</strong>
                        <span className="line-clamp-2 text-sm text-muted-foreground">
                          {a.summary}
                        </span>
                      </span>
                      <span
                        className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${
                          a.status === "active"
                            ? "bg-(--success-soft) text-(--success)"
                            : "bg-muted text-muted-foreground"
                        }`}
                      >
                        {a.status}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            {current && showNewAssistant && (
              <form
                id="new-assistant-form"
                onSubmit={createAssistant}
                className="grid max-w-xl gap-3 rounded-xl border border-border bg-card p-5 shadow-sm"
              >
                <h3 className="text-base font-semibold">New assistant</h3>
                <label htmlFor="a-name" className="text-sm font-medium">
                  Assistant name
                </label>
                <input
                  id="a-name"
                  className="rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  value={aName}
                  onChange={(e) => setAName(e.target.value)}
                  placeholder="Customer Support"
                  maxLength={160}
                />
                <label htmlFor="a-purpose" className="text-sm font-medium">
                  Purpose
                </label>
                <select
                  id="a-purpose"
                  className="rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  value={aPurpose}
                  onChange={(e) => setAPurpose(e.target.value)}
                >
                  {PURPOSES.map((p) => (
                    <option key={p}>{p}</option>
                  ))}
                </select>
                <Button type="submit" disabled={busy} className="justify-self-start">
                  Create assistant
                </Button>
              </form>
            )}
          </section>

          <details className="rounded-xl border border-border p-5">
            <summary className="cursor-pointer rounded-md text-base font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring">
              Workspaces ({workspaces.length})
            </summary>
            <p className="mt-2 text-sm text-muted-foreground">
              The selected workspace is used across the studio, including inbox, leads and
              knowledge.
            </p>
            <ul className="mt-4 grid gap-2">
              {workspaces.map((w) => (
                <li key={w.id}>
                  <button
                    type="button"
                    onClick={() => selectStudioWorkspace(w.id)}
                    aria-pressed={w.id === selected}
                    className={`w-full rounded-lg border px-3 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring ${w.id === selected ? "border-primary bg-accent font-medium" : "border-border"}`}
                  >
                    {w.name}
                    {w.id === selected ? (
                      <span className="sr-only"> (current workspace)</span>
                    ) : null}
                  </button>
                </li>
              ))}
            </ul>
            <form
              onSubmit={createWorkspace}
              className="mt-5 grid max-w-xl gap-2 border-t border-border pt-4"
            >
              <h3 className="text-base font-semibold">Add a workspace</h3>
              <label htmlFor="ws-name" className="text-sm font-medium">
                Name
              </label>
              <input
                id="ws-name"
                className="rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={wsName}
                onChange={(e) => setWsName(e.target.value)}
                placeholder="Your organization"
              />
              <label htmlFor="ws-site" className="text-sm font-medium">
                Website (optional)
              </label>
              <input
                id="ws-site"
                type="url"
                className="rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={wsSite}
                onChange={(e) => setWsSite(e.target.value)}
                placeholder="https://your-website.com"
              />
              <Button
                type="submit"
                disabled={busy}
                variant="outline"
                className="justify-self-start"
              >
                <Plus aria-hidden="true" />
                Create workspace
              </Button>
            </form>
          </details>
        </div>
      )}
    </StudioFrame>
  );
}

// ---------------------------------------------------------------------------
// Assistant editor. Model, greeting, language and knowledge binding go
// through the typed helpers in lib/api/studio (GET/PUT/DELETE /agents/{id},
// GET /agents/models). Nothing here invents a field the backend rejects.
// ---------------------------------------------------------------------------
