import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowLeft,
  BarChart3,
  Bot,
  BookOpen,
  Camera,
  CreditCard,
  HandHelping,
  Inbox,
  KeyRound,
  LayoutGrid,
  Megaphone,
  MessageCircle,
  MessagesSquare,
  Mic,
  Phone,
  Plug,
  Rocket,
  Settings,
  Store,
  UserRound,
  Users,
  Webhook,
  Workflow,
  Building2,
  Loader2,
  LogOut,
  Menu,
  Plus,
  Send,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { ApiError, messageOf } from "@/lib/api/client";
import { normalizeCitations, type Citation } from "@/lib/citations";
import { getMe, logout, type Me } from "@/lib/api/auth";
import {
  createAgent,
  createConversation,
  createProject,
  deleteAgent,
  getAgent,
  listAgentModels,
  listAgents,
  listProjects,
  sendMessage,
  updateAgent,
  updateProjectSettings,
  type Agent,
  type AgentModelOption,
  type Project,
} from "@/lib/api/studio";
import { listKnowledgeBases, type KnowledgeBase } from "@/lib/api/knowledge";
import type { ChannelPageKey } from "@/lib/studio-os";
import {
  canOpenAdminConsole,
  refreshStudioWorkspaces,
  selectStudioWorkspace,
  useStudioWorkspace,
} from "@/lib/studio-workspace";
import { Brand } from "./shell";
import { BottomNav } from "./bottom-nav";
import { CitationList, EmptyState, ErrorNotice, Notice, PageHeader } from "./studio-ui";

type Workspace = { id: string; name: string; website: string | null };
type Assistant = {
  id: string;
  name: string;
  purpose: string;
  /** Card subtitle: the stored description when there is one, never a bare "Other". */
  summary: string;
  status: string;
  instructions: string;
};
type ChatTurn = {
  role: "user" | "assistant";
  content: string;
  generated?: boolean;
  citations?: Citation[];
};

const FALLBACK_REPLY_NOTICE =
  "This reply was a fallback because the AI model is not available right now.";

// Assistant purpose is stored as the agent description so no backend field is invented.
const PURPOSES = ["Customer support", "Lead qualification", "Customer onboarding", "Other"];

const toWorkspace = (p: Project): Workspace => ({
  id: p.id,
  name: p.name,
  website: typeof p.settings["website"] === "string" ? (p.settings["website"] as string) : null,
});

const toAssistant = (a: Agent): Assistant => ({
  id: a.id,
  name: a.name,
  purpose: PURPOSES.includes(a.description ?? "") ? (a.description as string) : "Other",
  // Assistants created outside the purpose picker carry a free-text description;
  // show that text on the card instead of collapsing it to "Other".
  summary: a.description?.trim() ? a.description.trim() : "Website assistant",
  status: a.status,
  instructions: a.system_prompt ?? "",
});

// Studio navigation, in four groups. Every route the studio had stays reachable.
type NavItem =
  | { label: string; to: StudioNavPath }
  | { label: string; channel: ChannelPageKey }
  | { label: string; to: null };

type StudioNavPath =
  | "/studio/inbox"
  | "/studio/escalations"
  | "/studio/calls"
  | "/studio/marketing"
  | "/studio/leads"
  | "/studio/workflows"
  | "/studio/analytics"
  | "/studio/assistants"
  | "/studio/knowledge"
  | "/studio/marketplace"
  | "/studio/getting-started"
  | "/studio/integrations"
  | "/studio/webhooks"
  | "/studio/api-keys"
  | "/studio/team"
  | "/studio/billing"
  | "/studio/account";

const STUDIO_NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: "Start here",
    items: [
      { label: "Getting started", to: "/studio/getting-started" },
      { label: "Assistants", to: "/studio/assistants" },
      { label: "Your documents", to: "/studio/knowledge" },
      { label: "Website chat", channel: "website-chat" },
    ],
  },
  {
    title: "Customers",
    items: [
      { label: "Inbox", to: "/studio/inbox" },
      { label: "Leads", to: "/studio/leads" },
      { label: "Needs a person", to: "/studio/escalations" },
    ],
  },
  {
    title: "More channels",
    items: [
      { label: "WhatsApp", channel: "whatsapp" },
      { label: "Instagram", channel: "instagram" },
      { label: "Voice", channel: "voice" },
      { label: "Calls", to: "/studio/calls" },
    ],
  },
  {
    title: "Grow",
    items: [
      { label: "Marketing", to: "/studio/marketing" },
      { label: "Automations", to: "/studio/workflows" },
      { label: "Analytics", to: "/studio/analytics" },
      { label: "Marketplace", to: "/studio/marketplace" },
    ],
  },
  {
    title: "Settings",
    items: [
      { label: "Team", to: "/studio/team" },
      { label: "Billing", to: "/studio/billing" },
      { label: "Account", to: "/studio/account" },
      { label: "Integrations", to: "/studio/integrations" },
      { label: "Webhooks", to: "/studio/webhooks" },
      { label: "API keys", to: "/studio/api-keys" },
    ],
  },
];

// Theme v3 sidebar: small muted icon + label, indigo-tinted active row.
const NAV_ICONS: Record<string, typeof Inbox> = {
  "Getting started": Rocket,
  Assistants: Bot,
  "Your documents": BookOpen,
  "Website chat": MessagesSquare,
  Inbox,
  Leads: UserRound,
  "Needs a person": HandHelping,
  WhatsApp: MessageCircle,
  Instagram: Camera,
  Voice: Mic,
  Calls: Phone,
  Marketing: Megaphone,
  Automations: Workflow,
  Analytics: BarChart3,
  Marketplace: Store,
  Team: Users,
  Billing: CreditCard,
  Account: Settings,
  Integrations: Plug,
  Webhooks: Webhook,
  "API keys": KeyRound,
};

const NAV_ACTIVE = {
  "aria-current": "page",
  className: "bg-accent font-semibold text-accent-foreground",
} as const;

const NAV_ITEM_CLASS =
  "flex min-h-11 items-center gap-2.5 rounded-md px-3 py-2.5 text-[15px] outline-none transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background";

function NavIcon({ label }: { label: string }) {
  const Icon = NAV_ICONS[label] ?? LayoutGrid;
  return <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />;
}

function StudioNavItem({ item, onNavigate }: { item: NavItem; onNavigate?: () => void }) {
  if ("channel" in item) {
    return (
      <Link
        to="/studio/channels/$channel"
        params={{ channel: item.channel }}
        onClick={onNavigate}
        activeProps={NAV_ACTIVE}
        className={NAV_ITEM_CLASS}
      >
        <NavIcon label={item.label} />
        {item.label}
      </Link>
    );
  }
  if (item.to === null) {
    return (
      <span
        aria-disabled="true"
        title="Not connected yet"
        className="flex min-h-11 items-center gap-2.5 rounded-md px-3 py-2.5 text-[15px] text-muted-foreground"
      >
        <NavIcon label={item.label} />
        {item.label}
      </span>
    );
  }
  return (
    <Link to={item.to} onClick={onNavigate} activeProps={NAV_ACTIVE} className={NAV_ITEM_CLASS}>
      <NavIcon label={item.label} />
      {item.label}
    </Link>
  );
}

function WorkspaceSwitcher({ idSuffix = "" }: { idSuffix?: string }) {
  const workspace = useStudioWorkspace();
  if (!workspace.loaded) {
    return (
      <span className="flex items-center gap-2 text-sm text-muted-foreground" role="status">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        Loading workspace…
      </span>
    );
  }
  if (workspace.workspaces.length === 0) {
    return (
      <span className="flex items-center gap-2 text-sm text-muted-foreground">
        <Building2 className="size-4" aria-hidden="true" />
        No workspace yet
      </span>
    );
  }
  if (workspace.workspaces.length === 1) {
    return (
      <span
        className="flex min-w-0 items-center gap-2 rounded-full border border-border bg-muted px-3 py-1.5 text-sm font-medium"
        aria-label={`Current workspace: ${workspace.name}`}
      >
        <Building2 className="size-4 shrink-0" aria-hidden="true" />
        <span className="max-w-40 truncate sm:max-w-56">{workspace.name}</span>
      </span>
    );
  }
  const selectId = `studio-workspace-switcher${idSuffix}`;
  return (
    <span className="flex min-w-0 items-center gap-2">
      <label htmlFor={selectId} className="sr-only">
        Current workspace
      </label>
      <Building2 className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <select
        id={selectId}
        className="min-w-0 max-w-44 rounded-md border border-input bg-background px-2 py-1.5 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring sm:max-w-64"
        value={workspace.id ?? ""}
        onChange={(e) => selectStudioWorkspace(e.target.value)}
      >
        {workspace.workspaces.map((w) => (
          <option key={w.id} value={w.id}>
            {w.name}
          </option>
        ))}
      </select>
    </span>
  );
}

export function StudioFrame({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate();
  const [me, setMe] = useState<Me | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => {
    let cancelled = false;
    getMe()
      .then((found) => {
        if (!cancelled) setMe(found);
      })
      .catch(() => {
        if (!cancelled) setMe(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return (
    <div className="min-h-dvh bg-background text-foreground">
      <a
        href="#studio-content"
        className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-primary focus:px-4 focus:py-2 focus:font-medium focus:text-primary-foreground focus:outline-none"
      >
        Skip to studio content
      </a>
      <header className="sticky top-0 z-40 border-b border-border bg-background">
        <div className="mx-auto flex max-w-[90rem] flex-wrap items-center justify-between gap-x-3 gap-y-2 px-4 py-3 sm:px-5">
          <div className="flex min-w-0 items-center gap-3">
            <Link
              to="/studio"
              aria-label="OraOne OS home"
              className="shrink-0 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Brand />
            </Link>
            <span className="hidden h-6 w-px bg-border sm:block" aria-hidden="true" />
            <WorkspaceSwitcher />
          </div>
          <div className="flex min-w-0 items-center gap-2 text-sm sm:gap-3">
            {me && canOpenAdminConsole(me.platform_role) && (
              <Button asChild variant="ghost" size="sm">
                <Link to="/admin">
                  <ShieldCheck aria-hidden="true" />
                  <span className="hidden sm:inline">Admin console</span>
                  <span className="sm:hidden">Admin</span>
                </Link>
              </Button>
            )}
            <span className="hidden min-w-0 max-w-56 truncate text-muted-foreground lg:inline">
              {me?.email ?? ""}
            </span>
            <Button
              variant="outline"
              size="sm"
              aria-label="Sign out"
              onClick={async () => {
                await logout().catch(() => undefined);
                navigate({ to: "/auth/sign-in", replace: true });
              }}
            >
              <LogOut aria-hidden="true" />
              <span className="hidden sm:inline">Sign out</span>
            </Button>
          </div>
        </div>
        <div className="mx-auto max-w-[90rem] px-3 pb-2 text-sm font-medium md:hidden">
          <div className="flex items-center justify-between gap-3">
            <span className="min-w-0 truncate px-2 text-sm text-muted-foreground">
              {me?.email ?? "Studio"}
            </span>
            <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
              <SheetTrigger asChild>
                <Button variant="outline" size="sm" aria-haspopup="dialog">
                  <Menu aria-hidden="true" />
                  Menu
                </Button>
              </SheetTrigger>
              <SheetContent side="left" className="overflow-y-auto">
                <SheetHeader>
                  <SheetTitle>Studio sections</SheetTitle>
                  <SheetDescription>Choose where to go next.</SheetDescription>
                </SheetHeader>
                <div className="mt-4 px-1">
                  <WorkspaceSwitcher idSuffix="-mobile" />
                </div>
                <nav aria-label="All studio sections" className="mt-4 grid gap-5">
                  {STUDIO_NAV_GROUPS.map((group) => (
                    <section key={group.title} aria-label={group.title} className="grid gap-1">
                      <p className="px-3 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                        {group.title}
                      </p>
                      {group.items.map((item) => (
                        <div key={item.label}>
                          <StudioNavItem item={item} onNavigate={() => setMenuOpen(false)} />
                        </div>
                      ))}
                    </section>
                  ))}
                </nav>
              </SheetContent>
            </Sheet>
          </div>
        </div>
      </header>
      <div className="mx-auto flex w-full max-w-[90rem] items-start">
        <nav
          aria-label="Studio sections"
          className="sticky top-14 hidden h-[calc(100dvh-3.5rem)] w-60 shrink-0 overflow-y-auto border-r border-border px-3 py-5 text-sm font-medium lg:block"
        >
          <div className="grid gap-5">
            {STUDIO_NAV_GROUPS.map((group) => (
              <section key={group.title} aria-label={group.title} className="grid gap-1">
                <p className="px-3 pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                  {group.title}
                </p>
                <ul className="grid gap-0.5">
                  {group.items.map((item) => (
                    <li key={item.label}>
                      <StudioNavItem item={item} />
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </nav>
        <main
          id="studio-content"
          tabIndex={-1}
          className="w-full min-w-0 max-w-6xl flex-1 px-4 pt-8 pb-28 text-base outline-none sm:px-6 lg:pb-8"
        >
          {children}
        </main>
      </div>
      <BottomNav
        label="Studio quick navigation"
        onMore={() => setMenuOpen(true)}
        items={[
          { label: "Home", to: "/studio", icon: LayoutGrid, exact: true },
          { label: "Assistants", to: "/studio/assistants", icon: Bot },
          { label: "Inbox", to: "/studio/inbox", icon: Inbox },
          { label: "Leads", to: "/studio/leads", icon: UserRound },
        ]}
      />
    </div>
  );
}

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
    load();
  }, [load, reloadKey]);

  useEffect(() => {
    if (!selected) {
      setAssistants([]);
      return;
    }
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
            ) : assistants.length === 0 ? (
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
                {assistants.map((a) => (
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
