import { useEffect, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  BarChart3,
  BookOpen,
  Bot,
  Building2,
  CalendarCheck,
  Camera,
  CreditCard,
  HandHelping,
  Inbox,
  KeyRound,
  LayoutDashboard,
  LayoutGrid,
  Loader2,
  LogOut,
  Megaphone,
  Menu,
  MessageCircle,
  MessagesSquare,
  Mic,
  Phone,
  Plug,
  Rocket,
  Settings,
  ShieldCheck,
  Store,
  UserRound,
  Users,
  Webhook,
  Workflow,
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
import { getMe, logout, type Me } from "@/lib/api/auth";
import type { ChannelPageKey } from "@/lib/studio-os";
import {
  canOpenAdminConsole,
  selectStudioWorkspace,
  useStudioWorkspace,
} from "@/lib/studio-workspace";
import { Brand } from "./shell";
import { BottomNav } from "./bottom-nav";
import "./studio-core.css";

// Studio navigation, in four groups. Every route the studio had stays reachable.
type NavItem =
  | { label: string; to: StudioNavPath }
  | { label: string; channel: ChannelPageKey }
  | { label: string; to: null };

type StudioNavPath =
  | "/studio"
  | "/studio/inbox"
  | "/studio/escalations"
  | "/studio/calls"
  | "/studio/marketing"
  | "/studio/leads"
  | "/studio/booking-requests"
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
      { label: "Dashboard", to: "/studio" },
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
      { label: "Booking requests", to: "/studio/booking-requests" },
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

// Stitch sidebar: deep-teal panel, pale icon tiles, marigold active marker
// (colours in .studio-sidebar, src/styles/selected-2026.css).
const NAV_ICONS: Record<string, typeof Inbox> = {
  Dashboard: LayoutDashboard,
  "Getting started": Rocket,
  Assistants: Bot,
  "Your documents": BookOpen,
  "Website chat": MessagesSquare,
  Inbox,
  Leads: UserRound,
  "Booking requests": CalendarCheck,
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
  "group flex min-h-11 items-center gap-2 rounded-lg px-2 py-1.5 text-[13.5px] outline-none lg:min-h-10 transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background";

function NavIcon({ label }: { label: string }) {
  const Icon = NAV_ICONS[label] ?? LayoutGrid;
  return (
    <span className="grid size-6 shrink-0 place-items-center rounded-md bg-muted/70 text-muted-foreground transition-colors group-hover:bg-accent group-hover:text-primary">
      <Icon className="size-3.5" aria-hidden="true" />
    </span>
  );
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
        className="group flex min-h-11 items-center gap-2 rounded-lg px-2 py-1.5 text-[13.5px] text-muted-foreground lg:min-h-10"
      >
        <NavIcon label={item.label} />
        {item.label}
      </span>
    );
  }
  return (
    <Link
      to={item.to}
      onClick={onNavigate}
      activeProps={NAV_ACTIVE}
      activeOptions={{ exact: item.to === "/studio" }}
      className={NAV_ITEM_CLASS}
    >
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
        className="flex min-w-0 items-center gap-1.5 rounded-full border border-border bg-card px-2.5 py-1 text-[13px] font-medium"
        aria-label={`Current workspace: ${workspace.name}`}
      >
        <Building2 className="size-4 shrink-0" aria-hidden="true" />
        <span className="max-w-24 truncate min-[480px]:max-w-40 sm:max-w-56">{workspace.name}</span>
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
        className="min-h-11 min-w-0 max-w-44 rounded-md border border-input bg-background px-2 py-1.5 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring sm:max-w-64"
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
      <header className="sticky top-0 z-40 border-b border-border bg-canvas">
        <div className="mx-auto flex max-w-[90rem] items-center justify-between gap-x-2 px-3 py-2 sm:gap-x-3 sm:px-5">
          <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3">
            <Link
              to="/studio"
              aria-label="OraOne OS home"
              className="flex min-h-11 shrink-0 items-center rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Brand />
            </Link>
            <span className="hidden h-6 w-px bg-border sm:block" aria-hidden="true" />
            <WorkspaceSwitcher />
          </div>
          <div className="flex shrink-0 items-center gap-1.5 text-sm sm:gap-3">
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
            <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
              <SheetTrigger asChild>
                <Button
                  variant="outline"
                  size="sm"
                  aria-haspopup="dialog"
                  aria-label="Menu"
                  className="min-h-11 min-w-11 md:hidden"
                >
                  <Menu aria-hidden="true" />
                  <span className="hidden min-[480px]:inline">Menu</span>
                </Button>
              </SheetTrigger>
              <SheetContent
                side="left"
                className="studio-sidebar overflow-y-auto border-r-0 bg-[#0f5c54] text-white"
              >
                <SheetHeader>
                  <SheetTitle className="text-white">Studio sections</SheetTitle>
                  <SheetDescription>Choose where to go next.</SheetDescription>
                </SheetHeader>
                <div className="mt-4 px-1">
                  <WorkspaceSwitcher idSuffix="-mobile" />
                </div>
                <nav aria-label="All studio sections" className="mt-2.5 grid gap-3">
                  {STUDIO_NAV_GROUPS.map((group) => (
                    <section key={group.title} aria-label={group.title} className="grid gap-0.5">
                      <p className="px-2 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">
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
            <Button
              variant="outline"
              size="sm"
              className="min-h-11 min-w-11"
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
      </header>
      <div className="flex w-full items-start">
        <nav
          aria-label="Studio sections"
          className="studio-sidebar sticky top-[52px] hidden h-[calc(100dvh-52px)] w-60 shrink-0 overflow-y-auto bg-[#0f5c54] px-3 py-4 text-sm font-medium text-white lg:block"
        >
          <div className="grid gap-2.5">
            {STUDIO_NAV_GROUPS.map((group) => (
              <section key={group.title} aria-label={group.title} className="grid gap-0.5">
                <p className="px-2 pb-0.5 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">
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
          className="w-full min-w-0 max-w-6xl flex-1 px-4 pt-3.5 pb-24 text-base outline-none sm:px-5 sm:pt-4 lg:pb-5"
        >
          {children}
        </main>
      </div>
      <BottomNav
        label="Studio quick navigation"
        onMore={() => setMenuOpen(true)}
        moreExpanded={menuOpen}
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
