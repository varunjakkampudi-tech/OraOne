// Split from ../pages.tsx (UI batch B); behavior and exports preserved.
import { useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  Search,
  ArrowRight,
  ArrowUpRight,
  Check,
  Users,
  Settings,
  ShieldCheck,
  LockKeyhole,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { useWorkspace } from "@/lib/workspace-context";
import { Notice, Empty } from "./shared";
import {
  formatSampleNumber,
  formatSamplePercent,
  sampleDailyActivity,
  sampleMetrics,
} from "@/lib/oraone";

export function AnalyticsPage() {
  return (
    <>
      <Notice>
        These metrics are illustrative sample data, not measured production performance.
      </Notice>
      <div className="analytics-metrics">
        {[
          ["Conversations", formatSampleNumber(sampleMetrics.conversations), "Total sample volume"],
          [
            "AI resolution",
            formatSamplePercent(sampleMetrics.answeredByAiPercent),
            "Sample autonomous resolutions",
          ],
          ["Average response", "1.4s", "Illustrative response time"],
          ["Customer satisfaction", "Not connected yet", "Requires a feedback source"],
        ].map((m) => (
          <div key={m[0]}>
            <span>{m[0]}</span>
            <strong>{m[1]}</strong>
            <small>{m[2]}</small>
          </div>
        ))}
      </div>
      <div className="analytics-bars">
        <div className="panel-heading">
          <div>
            <h2>Conversations by day</h2>
            <p>Sample activity · last 7 days</p>
          </div>
          <span className="status-pill planned">Sample chart</span>
        </div>
        <div className="bar-chart">
          {sampleDailyActivity().map((row, i) => (
            <div className={`bar-group bar-height-${i}`} key={row.day}>
              <div className="bar-pair">
                <i />
                <i />
              </div>
              <span>{row.day}</span>
            </div>
          ))}
        </div>
        <div className="chart-legend">
          <span>
            <i className="legend-blue" />
            Total conversations
          </span>
          <span>
            <i className="legend-cyan" />
            AI resolved
          </span>
        </div>
      </div>
      <div className="feature-grid">
        <section className="detail-section">
          <h2>Top conversation topics</h2>
          {(
            [
              ["Product information", 38],
              ["Account support", 27],
              ["Getting started", 21],
              ["Pricing inquiries", 14],
            ] as const
          ).map(([topic, count], _i, rows) => (
            <div className="topic-row" key={topic}>
              <span>{topic}</span>
              <strong>
                {Math.round((count / rows.reduce((sum, row) => sum + row[1], 0)) * 100)}%
              </strong>
            </div>
          ))}
        </section>
        <section className="detail-section">
          <h2>Quality & optimization</h2>
          <p className="muted-copy">
            Review your assistant’s knowledge coverage and behavior before connecting a live model.
          </p>
          <Button asChild variant="outline">
            <Link to="/app/products/chat/knowledge/coverage">
              Knowledge coverage
              <ArrowRight />
            </Link>
          </Button>
        </section>
      </div>
    </>
  );
}

export function Integrations({ pagePath }: { pagePath: string }) {
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState("");
  const [open, setOpen] = useState(false);
  const integrations = [
    {
      name: "HubSpot",
      initial: "H",
      type: "CRM",
      desc: "Bring customer and lead context into one workspace.",
    },
    {
      name: "Google Calendar",
      initial: "G",
      type: "Scheduling",
      desc: "Connect customer inquiries with appointment scheduling.",
    },
    {
      name: "Slack",
      initial: "#",
      type: "Team communication",
      desc: "Keep your team informed about important conversations.",
    },
    {
      name: "Notion",
      initial: "N",
      type: "Knowledge",
      desc: "Use your team’s documentation as assistant knowledge.",
    },
    {
      name: "Salesforce",
      initial: "S",
      type: "CRM",
      desc: "Coordinate customer records and sales workflows.",
    },
    {
      name: "Webhooks",
      initial: "↗",
      type: "Developer",
      desc: "Connect workspace events to your own business tools.",
    },
  ];
  return (
    <>
      <Notice>
        Integration connections are not configured. No external accounts have been connected.
      </Notice>
      <div className="toolbar">
        <label className="search-field">
          <Search />
          <input
            aria-label="Search integrations"
            placeholder="Search integrations"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <span className="sample-label">0 live connections</span>
      </div>
      {pagePath.endsWith("/connected") ? (
        <Empty
          title="No integrations connected"
          text="Explore the catalog to see planned integrations. Webhooks are the only developer connection available today."
        />
      ) : (
        <div className="integration-grid">
          {integrations
            .filter((i) => i.name.toLowerCase().includes(query.toLowerCase()))
            .map((i, n) => (
              <article className="integration-card" key={i.name}>
                <div className="product-card-top">
                  <span className={`integration-logo integration-${n}`}>{i.initial}</span>
                  <span className="status-pill planned">
                    {i.name === "Webhooks"
                      ? "Available — not connected"
                      : "Planned — not available"}
                  </span>
                </div>
                <h2>{i.name}</h2>
                <span className="eyebrow">{i.type}</span>
                <p>{i.desc}</p>
                <Button
                  variant="outline"
                  onClick={() => {
                    setSelected(i.name);
                    setOpen(true);
                  }}
                >
                  View setup
                  <ArrowUpRight />
                </Button>
              </article>
            ))}
        </div>
      )}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogTitle>Connect {selected}</DialogTitle>
          <DialogDescription>
            Live {selected} connections require an authorized integration service. No credentials
            are collected in this preview.
          </DialogDescription>
          <div className="checklist-row">
            <span>1</span>Connect your workspace identity
          </div>
          <div className="checklist-row">
            <span>2</span>Authorize the integration provider
          </div>
          <div className="checklist-row">
            <span>3</span>Choose permitted data and events
          </div>
          <Button asChild variant="outline">
            <Link to="/docs">
              Integration documentation
              <ArrowRight />
            </Link>
          </Button>
        </DialogContent>
      </Dialog>
    </>
  );
}

export function TeamPage({ pagePath }: { pagePath: string }) {
  const [email, setEmail] = useState("");
  const [review, setReview] = useState(false);
  if (pagePath.endsWith("/invitations"))
    return (
      <div className="settings-form">
        <Notice>
          Invitations require a connected identity service. No invitation emails will be sent.
        </Notice>
        <h2>Bring your team together</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setReview(true);
          }}
        >
          <label>
            Email address
            <input
              type="email"
              required
              placeholder="teammate@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label>
            Workspace role
            <select>
              <option>Member</option>
              <option>Viewer</option>
              <option>Admin</option>
            </select>
          </label>
          <Button type="submit" variant="outline">
            Review invitation
            <ArrowRight />
          </Button>
          {review && (
            <p className="review-notice">
              Invitation draft for {email}. This invitation has not been sent.
            </p>
          )}
        </form>
      </div>
    );
  if (pagePath.endsWith("/roles") || pagePath.endsWith("/permissions"))
    return (
      <>
        <Notice>
          Permissions displayed here are a design specification, not an active authorization system.
        </Notice>
        <div className="feature-grid">
          {["Owner", "Admin", "Member", "Viewer"].map((r, i) => (
            <section key={r} className="feature-item">
              <ShieldCheck />
              <h2>{r}</h2>
              <p>
                {
                  [
                    "Manages the organization and workspace access.",
                    "Manages workspace settings and team access.",
                    "Works with permitted assistants and customer data.",
                    "Reads explicitly authorized workspace information.",
                  ][i]
                }
              </p>
            </section>
          ))}
        </div>
      </>
    );
  return (
    <>
      <Notice />
      <div className="data-table team-table">
        <div className="table-header">
          <span>Team member</span>
          <span>Role</span>
          <span>Status</span>
          <span>Joined</span>
        </div>
        {[
          ["Sample admin", "AM", "Admin"],
          ["Sarah Wilson", "SW", "Admin"],
          ["James Chen", "JC", "Member"],
        ].map((m) => (
          <div className="table-row" key={m[0]}>
            <span className="customer-name">
              <span className="avatar">{m[1]}</span>
              <span>
                <strong>{m[0]}</strong>
                <small>Sample team member</small>
              </span>
            </span>
            <span>{m[2]}</span>
            <span className="status-pill planned">Sample</span>
            <span>Demo record</span>
          </div>
        ))}
      </div>
    </>
  );
}

export function Billing({ pagePath }: { pagePath: string }) {
  return (
    <>
      <Notice>
        Access is free for everyone. No payment is required. Real consumption is unavailable until
        metering is connected.
      </Notice>
      <div className="billing-overview">
        <div>
          <span className="eyebrow">FREE ACCESS</span>
          <h2>Free for everyone</h2>
          <p>No paid plans, subscriptions or payment details are required.</p>
          <Button asChild variant="outline">
            <Link to="/pricing">
              View free access
              <ArrowRight />
            </Link>
          </Button>
        </div>
        <Users />
      </div>
      <section className="detail-section">
        <h2>Workspace usage</h2>
        <p className="muted-copy">Actual consumption has not been measured in this preview.</p>
        {["Conversations", "Knowledge storage", "AI model usage"].map((label) => (
          <div className="usage-line" key={label}>
            <span>{label}</span>
            <strong>Not connected</strong>
          </div>
        ))}
      </section>
      {(pagePath.endsWith("/invoices") || pagePath.endsWith("/payment-methods")) && (
        <Notice>
          Payments are not part of OraOne’s current offering. No payment information is collected.
        </Notice>
      )}
    </>
  );
}

const SETTINGS_SECTIONS: Record<string, { title: string; text: string; status: string }> = {
  "/app/settings/audit": {
    title: "Audit log",
    text: "Workspace activity history appears here once a live workspace is connected. No sample events are invented.",
    status: "Not connected",
  },
  "/app/settings/branding": {
    title: "Branding",
    text: "Logo, colours and widget appearance are configured per assistant in your account. This preview cannot save branding.",
    status: "Preview only",
  },
  "/app/settings/data": {
    title: "Data controls",
    text: "Export and deletion controls live in your signed-in account settings. No data is stored in this preview.",
    status: "Preview only",
  },
  "/app/settings/developers": {
    title: "Developers",
    text: "API keys and webhooks are managed from your signed-in workspace. No credentials exist in this preview.",
    status: "Not connected",
  },
  "/app/settings/members": {
    title: "Members",
    text: "Invite and manage workspace members from Team & Access in your signed-in workspace.",
    status: "Preview only",
  },
  "/app/settings/models": {
    title: "Models",
    text: "Assistant model choice is set per assistant in your account. No model is connected in this preview.",
    status: "Not connected",
  },
  "/app/settings/notifications": {
    title: "Workspace notifications",
    text: "Choose which workspace events notify your team once notifications are connected.",
    status: "Not connected",
  },
  "/app/settings/operations": {
    title: "Operations",
    text: "Service health and background jobs appear here for a live deployment. Nothing is running in this preview.",
    status: "Not connected",
  },
  "/app/settings/projects": {
    title: "Projects",
    text: "Projects group assistants and knowledge in a live workspace. This preview has no saved projects.",
    status: "Preview only",
  },
  "/app/settings/tasks": {
    title: "Tasks",
    text: "Follow-up tasks from conversations appear here in a live workspace. No tasks exist in this preview.",
    status: "Preview only",
  },
  "/app/settings/teams": {
    title: "Teams",
    text: "Teams and permissions are managed from Team & Access in your signed-in workspace.",
    status: "Preview only",
  },
  "/app/settings/webhooks": {
    title: "Webhooks",
    text: "Webhook endpoints are configured in your signed-in workspace. No endpoint receives events from this preview.",
    status: "Not connected",
  },
  "/app/account/sessions": {
    title: "Sessions",
    text: "Signed-in devices and session revocation live in your account. This sample identity has no sessions.",
    status: "Preview only",
  },
  "/app/account/notifications": {
    title: "Your notifications",
    text: "Personal notification choices apply to your signed-in account. Nothing is sent from this preview.",
    status: "Not connected",
  },
  "/app/workspaces": {
    title: "Your workspaces",
    text: "This preview shows one sample workspace and one empty preview workspace. Real workspaces are created in your account.",
    status: "Preview only",
  },
};

export function SettingsPage({ pagePath }: { pagePath: string }) {
  const { workspace } = useWorkspace();
  const [saved, setSaved] = useState(false);
  const [name, setName] = useState(pagePath.includes("/account") ? "Sample admin" : workspace);
  const security = pagePath.includes("/security");
  if (pagePath.endsWith("/api-keys"))
    return (
      <>
        <Notice>No API keys are generated or stored here.</Notice>
        <h2>Workspace API keys</h2>
        <p>Credentials require authorized issuance, workspace scopes and revocation.</p>
        <Button disabled>Generate key unavailable</Button>
      </>
    );
  const section = SETTINGS_SECTIONS[pagePath];
  if (section)
    return (
      <>
        <Notice>This is a sample preview. Nothing here is connected, saved or sent.</Notice>
        <section className="detail-section">
          <h2>{section.title}</h2>
          <p className="muted-copy">{section.text}</p>
          <span className="status-pill planned">{section.status}</span>
        </section>
      </>
    );
  if (pagePath === "/app/account/security")
    return (
      <>
        <Notice>This is a sample identity, not your signed-in account.</Notice>
        <h2>Personal account access</h2>
        <p>Email-code sign-in is also your recovery path; no password is used.</p>
        <Button asChild>
          <Link to="/auth/sign-in">Open email-code sign-in</Link>
        </Button>
      </>
    );
  return (
    <div className="form-layout">
      <form
        className="settings-form"
        onSubmit={(e) => {
          e.preventDefault();
          setSaved(true);
        }}
      >
        <Notice />
        <h2>
          {security
            ? "Security configuration"
            : pagePath.includes("/account")
              ? "Personal information"
              : "Workspace details"}
        </h2>
        <p className="muted-copy">Review the information and preferences for this workspace.</p>
        {security ? (
          <>
            <div className="security-setting">
              <ShieldCheck />
              <div>
                <h3>Multi-factor authentication</h3>
                <p>Requires a connected identity provider.</p>
              </div>
              <span className="status-pill planned">Not configured</span>
            </div>
            <div className="security-setting">
              <LockKeyhole />
              <div>
                <h3>API credentials</h3>
                <p>No keys have been generated in this preview.</p>
              </div>
            </div>
          </>
        ) : (
          <>
            <label>
              {pagePath.includes("/account") ? "Display name" : "Workspace name"}
              <input required value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label>
              {pagePath.includes("/account") ? "Email address" : "Workspace website"}
              <input
                type={pagePath.includes("/account") ? "email" : "url"}
                placeholder={
                  pagePath.includes("/account") ? "Your email address" : "Your website address"
                }
              />
            </label>
            <label>
              Timezone
              <select>
                <option>Asia / Kolkata (UTC +05:30)</option>
                <option>UTC</option>
                <option>America / New York</option>
              </select>
            </label>
            <label>
              Language
              <select>
                <option>English</option>
                <option>Hindi</option>
              </select>
            </label>
            <label className="checkbox-field">
              <input type="checkbox" defaultChecked />
              Include workspace activity in notification previews
            </label>
            <div className="form-actions">
              <Button
                variant="outline"
                type="button"
                onClick={() => {
                  setName(workspace);
                  setSaved(false);
                }}
              >
                Reset
              </Button>
              <Button type="submit">
                Apply to preview
                <Check />
              </Button>
            </div>
          </>
        )}
        {saved && (
          <p className="review-notice">
            Preferences updated for this preview only. They are not stored.
          </p>
        )}
      </form>
      <aside className="context-aside">
        <Settings />
        <h3>Your workspace, your way.</h3>
        <p>
          Workspace settings are shared by permitted team members. Personal settings apply only to
          your account.
        </p>
        <Link to="/app/account/preferences">
          Personal preferences
          <ArrowRight />
        </Link>
        <Link to="/docs/getting-started">
          Workspace documentation
          <ArrowUpRight />
        </Link>
      </aside>
    </div>
  );
}
