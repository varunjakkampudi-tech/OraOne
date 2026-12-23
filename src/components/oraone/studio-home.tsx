import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { BookOpen, Bot, Building2, Check, ChevronRight, Globe, Loader2, Plus } from "lucide-react";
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
import { OraCore } from "./studio-core";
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
      <OraCore>
        <PageHeader
          title="Your assistants"
          description="Create, teach from your content, add to your website."
          live={live}
        />
        <p className="ora-card mt-3 p-4 text-sm leading-snug">
          Your assistants answer customer questions on your website and capture leads automatically.
          <span className="mt-1 block text-[13px] text-muted-foreground">
            Website chat is live today · WhatsApp &amp; voice calls coming soon
          </span>
        </p>
        {error && (
          <div className="mt-3">
            <ErrorNotice
              message={`${error} Check your connection and try again.`}
              onRetry={retry}
            />
          </div>
        )}
        <ol aria-label="Three steps to go live" className="mt-3 grid gap-2 sm:grid-cols-3">
          {[
            {
              n: "1",
              step: "Create your assistant",
              text: "Name it, describe your business.",
              to: "/studio/assistants" as const,
              icon: Bot,
            },
            {
              n: "2",
              step: "Add your documents",
              text: "Price lists, policies, FAQs.",
              to: "/studio/knowledge" as const,
              icon: BookOpen,
            },
            {
              n: "3",
              step: "Add it to your website",
              text: "One line of code. Leads come to you.",
              to: "/studio/getting-started" as const,
              icon: Globe,
            },
          ].map((item) => (
            <li key={item.step}>
              <Link
                to={item.to}
                className="group flex h-full items-start gap-2.5 rounded-xl border border-border bg-card p-3 shadow-sm outline-none transition hover:border-primary/40 hover:shadow focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span className="relative grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-primary">
                  <item.icon className="size-[18px]" aria-hidden="true" />
                  <span className="absolute -top-1.5 -right-1.5 grid size-4 place-items-center rounded-full bg-primary text-[10px] font-semibold text-primary-foreground">
                    {item.n}
                  </span>
                </span>
                <span className="min-w-0">
                  <strong className="block text-sm font-semibold tracking-[-0.01em]">
                    {item.step}
                  </strong>
                  <span className="mt-0.5 block text-[13px] leading-snug text-muted-foreground">
                    {item.text}
                  </span>
                </span>
                <ChevronRight
                  className="mt-1 ml-auto size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5"
                  aria-hidden="true"
                />
              </Link>
            </li>
          ))}
        </ol>
        {workspaces === null ? (
          <p className="mt-4 flex items-center gap-2 text-sm text-muted-foreground" role="status">
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            Loading your assistants…
          </p>
        ) : (
          <div className="mt-4 grid gap-4">
            <section aria-labelledby="assistants-heading" className="grid gap-2.5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 id="assistants-heading" className="text-base font-semibold tracking-[-0.01em]">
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
                <EmptyState title="No workspace yet." icon={Building2}>
                  Add one below — it holds your assistants and leads.
                </EmptyState>
              ) : visibleAssistants.length === 0 ? (
                <EmptyState
                  title="No assistants yet."
                  icon={Bot}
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
                  Create one to answer website visitors.
                </EmptyState>
              ) : (
                <ul className="grid gap-2 md:grid-cols-2">
                  {visibleAssistants.map((a) => (
                    <li key={a.id}>
                      <Link
                        to="/studio/assistants/$id"
                        params={{ id: a.id }}
                        className="group flex h-full items-center gap-2.5 rounded-xl border border-border bg-card p-3 shadow-sm outline-none transition hover:border-primary/40 hover:shadow focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-primary">
                          <Bot className="size-[18px]" aria-hidden="true" />
                        </span>
                        <span className="min-w-0 flex-1">
                          <strong className="block truncate text-sm font-semibold">{a.name}</strong>
                          <span className="line-clamp-1 text-[13px] text-muted-foreground">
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
                        <ChevronRight
                          className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5"
                          aria-hidden="true"
                        />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
              {current && showNewAssistant && (
                <form
                  id="new-assistant-form"
                  onSubmit={createAssistant}
                  className="grid max-w-xl gap-2 rounded-xl border border-border bg-card p-3.5 shadow-sm"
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

            <details className="rounded-xl border border-border bg-card p-3.5 shadow-sm">
              <summary className="cursor-pointer rounded-md text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring">
                Workspaces ({workspaces.length})
              </summary>
              <p className="mt-1 text-[13px] text-muted-foreground">
                Used across inbox, leads and knowledge.
              </p>
              <ul className="mt-2.5 grid gap-1.5">
                {workspaces.map((w) => (
                  <li key={w.id}>
                    <button
                      type="button"
                      onClick={() => selectStudioWorkspace(w.id)}
                      aria-pressed={w.id === selected}
                      className={`flex w-full items-center gap-2 rounded-lg border px-2.5 py-2 text-sm text-left outline-none transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring ${w.id === selected ? "border-primary/50 bg-accent font-medium" : "border-border"}`}
                    >
                      <Building2
                        className="size-4 shrink-0 text-muted-foreground"
                        aria-hidden="true"
                      />
                      <span className="min-w-0 flex-1 truncate">{w.name}</span>
                      {w.id === selected ? (
                        <>
                          <Check className="size-4 shrink-0 text-primary" aria-hidden="true" />
                          <span className="sr-only"> (current workspace)</span>
                        </>
                      ) : null}
                    </button>
                  </li>
                ))}
              </ul>
              <form
                onSubmit={createWorkspace}
                className="mt-3 grid max-w-xl gap-2 border-t border-border pt-3"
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
      </OraCore>
    </StudioFrame>
  );
}

// ---------------------------------------------------------------------------
// Assistant editor. Model, greeting, language and knowledge binding go
// through the typed helpers in lib/api/studio (GET/PUT/DELETE /agents/{id},
// GET /agents/models). Nothing here invents a field the backend rejects.
// ---------------------------------------------------------------------------
