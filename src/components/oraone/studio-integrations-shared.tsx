import type { IntegrationCatalogEntry } from "@/lib/api/integrations";
import { ProductGuide } from "./product-guide";
import { Loading, Notice } from "./studio-ui";
import { useStudioWorkspace } from "@/lib/studio-workspace";

type ConnectGuide = { whatItDoes: string; steps: [string, ...string[]] };

// What the user creates in each provider's console. Setting names come from the
// server (required_settings); values are never shown or stored in the browser.
const CONNECT_GUIDES: Record<string, ConnectGuide> = {
  google_calendar: {
    whatItDoes:
      "Links a Google account so OraOne can create and update calendar events. Event sync is planned, so connecting only links the account.",
    steps: [
      "In Google Cloud Console, pick or create a project, enable the Google Calendar API, and set up the OAuth consent screen.",
      "Create an OAuth client ID of type Web application. Add the redirect URI /api/integrations/oauth/callback on your OraOne host.",
    ],
  },
  google_sheets: {
    whatItDoes:
      "Links a Google account so OraOne can export captured leads to a spreadsheet. Export is planned, so connecting only links the account.",
    steps: [
      "In Google Cloud Console, pick or create a project, enable the Google Sheets API, and set up the OAuth consent screen.",
      "Create an OAuth client ID of type Web application. Add the redirect URI /api/integrations/oauth/callback on your OraOne host.",
    ],
  },
  slack: {
    whatItDoes:
      "Links a Slack workspace so OraOne can post notifications to a channel. Posting is planned, so connecting only links the workspace.",
    steps: [
      "At api.slack.com/apps, create an app for your workspace.",
      "Under OAuth & Permissions, add the redirect URL /api/integrations/oauth/callback and the chat:write bot scope.",
    ],
  },
  hubspot: {
    whatItDoes:
      "Links a HubSpot account so OraOne can sync contacts. Contact sync is planned, so connecting only links the account.",
    steps: [
      "At developers.hubspot.com, create a public app.",
      "Add the redirect URL /api/integrations/oauth/callback and request the crm.objects.contacts read and write scopes.",
    ],
  },
  notion: {
    whatItDoes:
      "Links a Notion workspace so OraOne can read pages you share with it. Page sync is planned, so connecting only links the workspace.",
    steps: [
      "At notion.so/my-integrations, create a public integration and turn on OAuth.",
      "Set the redirect URI to /api/integrations/oauth/callback on your OraOne host.",
    ],
  },
  zapier: {
    whatItDoes: "Zapier is planned. Inbound Zap triggers are not available yet.",
    steps: ["Until this ships, send events to a Zapier catch hook from the Webhooks page."],
  },
  make: {
    whatItDoes: "Make is planned. Inbound scenario triggers are not available yet.",
    steps: ["Until this ships, send events to a Make custom webhook from the Webhooks page."],
  },
  generic_webhook: {
    whatItDoes:
      "The signed webhook sender is planned for per-workspace setup. Today, use the Webhooks page.",
    steps: [
      "Your endpoint must be a public HTTPS URL.",
      'Verify X-OraOne-Signature: it is t=<timestamp>,v1=<hex HMAC-SHA256 of "<timestamp>.<raw body>" keyed with your signing secret>. Reject timestamps older than five minutes.',
    ],
  },
};

const DEFAULT_GUIDE: ConnectGuide = {
  whatItDoes: "This connector is planned. Setup steps appear here when it is available.",
  steps: ["No setup is needed yet."],
};

function connectGuideFor(entry: IntegrationCatalogEntry): ConnectGuide {
  const guide = Object.prototype.hasOwnProperty.call(CONNECT_GUIDES, entry.catalog.provider)
    ? CONNECT_GUIDES[entry.catalog.provider]
    : undefined;
  return guide ?? DEFAULT_GUIDE;
}

export function HowToConnect({ entry }: { entry: IntegrationCatalogEntry }) {
  const guide = connectGuideFor(entry);
  const settings = entry.catalog.required_settings;
  const needs: [string, ...string[]] = [...guide.steps];
  if (settings.length > 0) {
    needs.push(
      `On the OraOne server, set ${settings.join(" and ")}. Their values are never shown here.`,
    );
  }
  return (
    <details className="mt-3 text-sm">
      <summary className="cursor-pointer font-medium">How to connect</summary>
      <div className="mt-2">
        <ProductGuide whatItDoes={guide.whatItDoes} needs={needs} />
      </div>
    </details>
  );
}

export function StatusPill({
  tone,
  children,
}: {
  tone: "ok" | "muted" | "warn";
  children: string;
}) {
  const cls =
    tone === "ok"
      ? "border-[var(--success)] text-[var(--success)]"
      : tone === "warn"
        ? "border-destructive text-destructive"
        : "border-border text-muted-foreground";
  return <span className={`rounded-full border px-2 py-0.5 text-sm ${cls}`}>{children}</span>;
}

export function WorkspaceGate({
  workspace,
  children,
}: {
  workspace: ReturnType<typeof useStudioWorkspace>;
  children: React.ReactNode;
}) {
  if (workspace.error)
    return (
      <div className="mt-4">
        <Notice kind="error">{workspace.error}</Notice>
      </div>
    );
  if (!workspace.loaded) return <Loading label="Loading your workspace…" />;
  if (!workspace.id) return <p className="mt-6 text-muted-foreground">Create a workspace first.</p>;
  return <>{children}</>;
}
