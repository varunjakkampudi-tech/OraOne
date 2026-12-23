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
        <h2>Invite by email</h2>
        <p className="muted-copy">Passwordless email invite. No password is ever set.</p>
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
              placeholder="colleague@yourbusiness.in"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label>
            Workspace role
            <select>
              <option>Staff</option>
              <option>Manager</option>
              <option>Owner</option>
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
          {["Owner", "Manager", "Staff"].map((r, i) => (
            <section key={r} className="feature-item">
              <ShieldCheck />
              <h2>{r}</h2>
              <p>
                {
                  [
                    "Full control of business, settings and team.",
                    "Reply to leads, update knowledge and invite staff.",
                    "View Front Desk Inbox and reply to website chat.",
                  ][i]
                }
              </p>
            </section>
          ))}
        </div>
        <section className="detail-section">
          <h2>Permissions</h2>
          <div className="usage-line">
            <span>Reply to website chat</span>
            <strong>Owner · Manager · Staff</strong>
          </div>
          <div className="usage-line">
            <span>Edit business hours</span>
            <strong>Owner · Manager</strong>
          </div>
          <div className="usage-line">
            <span>Invite team members</span>
            <strong>Owner · Manager</strong>
          </div>
          <div className="usage-line">
            <span>Manage settings</span>
            <strong>Owner</strong>
          </div>
        </section>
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
          ["Meera Nair (Sample)", "MN", "Owner"],
          ["Priya Sharma (Sample)", "PS", "Manager"],
          ["Karthik Reddy (Sample)", "KR", "Staff"],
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
            <span>Sample record</span>
          </div>
        ))}
      </div>
    </>
  );
}

export function Billing({ pagePath }: { pagePath: string }) {
  const notice = (
    <Notice>
      Billing opens at launch, no card needed today. Website AI chat and lead capture are live
      during Early Access.
    </Notice>
  );
  if (pagePath.endsWith("/plans"))
    return (
      <>
        {notice}
        <p className="muted-copy">
          Compare features for local businesses. No prices or card needed today.
        </p>
        <div className="feature-grid">
          {[
            [
              "Starter",
              "Website AI chat & lead capture · 1 business workspace · 1 team member · Front Desk Inbox",
            ],
            [
              "Growth",
              "Website AI chat & lead capture · Up to 3 workspaces · Up to 5 team members · Custom greeting & tone · WhatsApp & voice calls (Coming soon)",
            ],
            [
              "Pro",
              "Website AI chat & lead capture · Unlimited workspaces · Unlimited team members · Priority onboarding · WhatsApp & voice calls (Coming soon)",
            ],
          ].map(([name, features]) => (
            <section key={name} className="feature-item">
              <h2>{name}</h2>
              <p>{features}</p>
              <span className="status-pill planned">Early Access</span>
            </section>
          ))}
        </div>
      </>
    );
  if (pagePath.endsWith("/subscription"))
    return (
      <>
        {notice}
        <section className="detail-section">
          <h2>Free during launch preview</h2>
          <p className="muted-copy">
            Full access to early preview features. No subscription is active and nothing is charged.
          </p>
          <div className="usage-line">
            <span>Active channels</span>
            <strong>Website chat (Live)</strong>
          </div>
          <div className="usage-line">
            <span>Roadmap</span>
            <strong>WhatsApp & voice calls (Coming soon)</strong>
          </div>
        </section>
      </>
    );
  if (pagePath.endsWith("/invoices"))
    return (
      <>
        {notice}
        <Empty
          title="No invoices yet"
          text="Billing is not open yet. Your invoices will appear here once launch plans begin."
        />
      </>
    );
  if (pagePath.endsWith("/payment-methods"))
    return (
      <>
        {notice}
        <Empty
          title="No payment method needed today"
          text="You do not need to add a card during Early Access. We will email you before billing opens."
        />
      </>
    );
  return (
    <>
      {notice}
      <div className="billing-overview">
        <div>
          <span className="eyebrow">EARLY ACCESS</span>
          <h2>Billing opens at launch</h2>
          <p>No card needed today. No paid plans, subscriptions or payment details are required.</p>
          <Button asChild variant="outline">
            <Link to="/app/billing/plans">
              View plans
              <ArrowRight />
            </Link>
          </Button>
        </div>
        <Users />
      </div>
      <section className="detail-section">
        <h2>{pagePath.endsWith("/usage") ? "Usage this month" : "Workspace usage"}</h2>
        <p className="muted-copy">Actual consumption has not been measured in this preview.</p>
        {[
          "Website chat conversations",
          "Leads captured",
          "Knowledge sources active",
          "Team members",
        ].map((label) => (
          <div className="usage-line" key={label}>
            <span>{label}</span>
            <strong>Not connected</strong>
          </div>
        ))}
        <div className="usage-line">
          <span>Website chat</span>
          <strong>Live</strong>
        </div>
        <div className="usage-line">
          <span>WhatsApp & voice calls</span>
          <strong>Coming soon</strong>
        </div>
      </section>
    </>
  );
}

const SETTINGS_SECTIONS: Record<
  string,
  { title: string; text: string; status: string; rows?: [string, string][] }
> = {
  "/app/settings/audit": {
    title: "Audit log",
    text: "Workspace activity history appears here once a live workspace is connected. No sample events are invented.",
    status: "Not connected",
    rows: [
      ["Workspace activity", "Appears here once connected"],
      ["No sample events", "Nothing is invented"],
    ],
  },
  "/app/settings/branding": {
    title: "Branding",
    text: "Logo, colours and widget appearance are configured per assistant in your account. This preview cannot save branding.",
    status: "Preview only",
    rows: [
      ["Brand colour", "Deep Teal (#0F5C54)"],
      ["Accent", "Marigold (#E8A33D)"],
      ["Website chat greeting", "Set per assistant in your account"],
    ],
  },
  "/app/settings/data": {
    title: "Data Export & Delete",
    text: "Export and deletion controls live in your signed-in account settings. No data is stored in this preview.",
    status: "Preview only",
    rows: [
      ["Workspace archive", "Leads, chat summaries and knowledge docs"],
      ["Export format", "CSV or JSON"],
      ["Delete workspace data", "Available in your signed-in account"],
    ],
  },
  "/app/settings/developers": {
    title: "Developers Overview",
    text: "API keys and webhooks are managed from your signed-in workspace. No credentials exist in this preview.",
    status: "Not connected",
    rows: [
      ["Website Chat", "Live"],
      ["API Access", "Managed in your signed-in workspace"],
      ["Webhooks", "Managed in your signed-in workspace"],
      ["WhatsApp & Voice API", "Coming soon"],
    ],
  },
  "/app/settings/members": {
    title: "Members",
    text: "Invite and manage workspace members from Team & Access in your signed-in workspace.",
    status: "Preview only",
    rows: [
      ["Owner", "Full control of business, settings and team"],
      ["Manager", "Reply to leads, update knowledge, invite staff"],
      ["Staff", "View Front Desk Inbox and reply to website chat"],
    ],
  },
  "/app/settings/models": {
    title: "Assistant Reply Style",
    text: "Assistant model choice is set per assistant in your account. No model is connected in this preview.",
    status: "Not connected",
    rows: [
      ["Fast & Friendly", "Recommended — quick, warm replies"],
      ["Detailed & Thorough", "Longer answers for services and FAQs"],
      ["Short & Direct", "Brief replies for busy website visitors"],
    ],
  },
  "/app/settings/notifications": {
    title: "Notification Settings",
    text: "Choose which workspace events notify your team once notifications are connected.",
    status: "Not connected",
    rows: [
      ["Email alerts for new leads", "Choose in your signed-in account"],
      ["Daily summary email", "Choose in your signed-in account"],
      ["WhatsApp alerts", "Coming soon"],
      ["Voice call alerts", "Coming soon"],
    ],
  },
  "/app/settings/operations": {
    title: "Hours & Holidays",
    text: "Service health and background jobs appear here for a live deployment. Nothing is running in this preview.",
    status: "Not connected",
    rows: [
      ["Mon – Sat", "Set your opening hours in your account"],
      ["Sunday", "Set your opening hours in your account"],
      ["Upcoming holiday", "Add holidays in your account"],
    ],
  },
  "/app/settings/projects": {
    title: "Projects",
    text: "Projects group assistants and knowledge in a live workspace. This preview has no saved projects.",
    status: "Preview only",
    rows: [
      ["Projects", "Group assistants and knowledge"],
      ["Saved projects", "None in this preview"],
    ],
  },
  "/app/settings/tasks": {
    title: "Background Tasks Status",
    text: "Follow-up tasks from conversations appear here in a live workspace. No tasks exist in this preview.",
    status: "Preview only",
    rows: [
      ["Website pages sync", "Status appears for a live workspace"],
      ["Knowledge indexing", "Status appears for a live workspace"],
      ["Leads export", "Status appears for a live workspace"],
    ],
  },
  "/app/settings/teams": {
    title: "Teams",
    text: "Teams and permissions are managed from Team & Access in your signed-in workspace.",
    status: "Preview only",
    rows: [
      ["Front Desk Team", "Website chat: Live"],
      ["WhatsApp & Voice team", "Coming soon"],
    ],
  },
  "/app/settings/webhooks": {
    title: "Webhooks",
    text: "Webhook endpoints are configured in your signed-in workspace. No endpoint receives events from this preview.",
    status: "Not connected",
    rows: [
      ["Endpoint", "Configured in your signed-in workspace"],
      ["Events", "Lead captured · Slot confirmed"],
      ["Recent delivery", "Appears once an endpoint is connected"],
    ],
  },
  "/app/account/sessions": {
    title: "Active sessions",
    text: "Signed-in devices and session revocation live in your account. This sample identity has no sessions.",
    status: "Preview only",
    rows: [
      ["This device", "Sign-in uses a 6-digit email code"],
      ["Other devices", "Listed in your signed-in account"],
      ["Sign out other devices", "Available in your signed-in account"],
    ],
  },
  "/app/account/notifications": {
    title: "Notifications",
    text: "Personal notification choices apply to your signed-in account. Nothing is sent from this preview.",
    status: "Not connected",
    rows: [
      ["Email alerts for new leads", "Instant notification when a customer enquires"],
      ["Daily summary email", "Choose in your signed-in account"],
      ["WhatsApp alerts", "Coming soon"],
      ["Voice call alerts", "Coming soon"],
    ],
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
        <h2>API Keys</h2>
        <p>
          Share masked keys only with your trusted web developer. No keys exist in this preview;
          credentials require authorized issuance, workspace scopes and revocation.
        </p>
        <Button disabled>+ New API key unavailable in preview</Button>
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
          {section.rows?.map(([label, value]) => (
            <div className="usage-line" key={label}>
              <span>{label}</span>
              <strong>{value}</strong>
            </div>
          ))}
          <span className="status-pill planned">{section.status}</span>
        </section>
      </>
    );
  if (pagePath === "/app/account/security")
    return (
      <>
        <Notice>This is a sample identity, not your signed-in account.</Notice>
        <h2>Security</h2>
        <p>
          Your account uses passwordless email-code sign-in. There is no password to remember or
          leak. Every sign-in sends a 6-digit code to your email.
        </p>
        <div className="usage-line">
          <span>Passwordless email code</span>
          <strong>Verified sign-in method</strong>
        </div>
        <div className="usage-line">
          <span>Extra verification on new devices</span>
          <strong>Set in your signed-in account</strong>
        </div>
        <div className="usage-line">
          <span>Recent sign-ins</span>
          <strong>Shown in your signed-in account</strong>
        </div>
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
            ? "Security Settings"
            : pagePath === "/app/account"
              ? "Account Overview"
              : pagePath.endsWith("/profile")
                ? "Profile"
                : pagePath.endsWith("/preferences")
                  ? "Preferences"
                  : pagePath === "/app/settings"
                    ? "Business Settings"
                    : "General Details"}
        </h2>
        <p className="muted-copy">
          {pagePath.includes("/account")
            ? "Manage your identity, sign-in security and active reception channels."
            : "Manage your business profile, branding, hours and active projects."}
        </p>
        {pagePath === "/app/account" && (
          <>
            <div className="usage-line">
              <span>Website chat</span>
              <strong>Live</strong>
            </div>
            <div className="usage-line">
              <span>WhatsApp</span>
              <strong>Coming soon</strong>
            </div>
            <div className="usage-line">
              <span>Voice calls</span>
              <strong>Coming soon</strong>
            </div>
          </>
        )}
        {pagePath === "/app/settings" && (
          <>
            <div className="usage-line">
              <span>Website chat</span>
              <strong>Live</strong>
            </div>
            <div className="usage-line">
              <span>WhatsApp & voice calls</span>
              <strong>Coming soon</strong>
            </div>
          </>
        )}
        {security ? (
          <>
            <div className="security-setting">
              <ShieldCheck />
              <div>
                <h3>Passwordless email sign-in</h3>
                <p>Every sign-in sends a 6-digit code to your email. No password is used.</p>
              </div>
              <span className="status-pill">Verified</span>
            </div>
            <div className="security-setting">
              <LockKeyhole />
              <div>
                <h3>Extra verification on new browsers</h3>
                <p>Confirm new devices via email code, in your signed-in account.</p>
              </div>
            </div>
          </>
        ) : (
          <>
            <label>
              {pagePath.includes("/account") ? "Full name" : "Business name"}
              <input required value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label>
              {pagePath.includes("/account") ? "Work email" : "Website URL"}
              <input
                type={pagePath.includes("/account") ? "email" : "url"}
                placeholder={
                  pagePath.includes("/account") ? "Your email address" : "Your website address"
                }
              />
            </label>
            {pagePath.includes("/account") ? (
              <>
                <label>
                  Role
                  <input placeholder="Owner" />
                </label>
                <label>
                  Primary business
                  <input placeholder="Your business name" />
                </label>
              </>
            ) : (
              <>
                <label>
                  Category
                  <input placeholder="Salon & Beauty" />
                </label>
                <label>
                  City
                  <input placeholder="Hyderabad" />
                </label>
                <label>
                  Area / Address
                  <input placeholder="Your area and address" />
                </label>
              </>
            )}
            <label>
              Time zone
              <select>
                <option>(UTC+05:30) Chennai, Kolkata, Mumbai, New Delhi</option>
                <option>UTC</option>
                <option>America / New York</option>
              </select>
            </label>
            <label>
              Language
              <select>
                <option>English</option>
                <option disabled>Telugu — Coming soon</option>
              </select>
            </label>
            <label>
              Date format
              <select>
                <option>DD/MM/YYYY</option>
                <option>MM/DD/YYYY</option>
              </select>
            </label>
            <label className="checkbox-field">
              <input type="checkbox" defaultChecked />
              Email alerts for new leads (preview only)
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
