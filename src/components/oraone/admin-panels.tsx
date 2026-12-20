import { useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  Activity,
  ArrowUpRight,
  Building2,
  ChartNoAxesCombined,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  Flag,
  LockKeyhole,
  Network,
  Search,
  Settings,
  ShieldCheck,
  Users,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { products } from "@/lib/oraone";
import { tableDefinitions, type AdminRecord, type TableDefinition } from "./admin-sections";

export function AdminOverview() {
  return (
    <>
      <div className="admin-metrics">
        {[
          { title: "Registered users", text: "Identity directory required", icon: Users },
          { title: "Organizations", text: "Organization service required", icon: Building2 },
          { title: "Free access", text: "No payments required", icon: CreditCard },
          { title: "AI usage", text: "Metering service required", icon: ChartNoAxesCombined },
        ].map((m) => (
          <article key={m.title}>
            <div>
              <span>{m.title}</span>
              <m.icon />
            </div>
            <strong>—</strong>
            <p>{m.text}</p>
          </article>
        ))}
      </div>
      <section className="admin-section">
        <h2>Platform health</h2>
        <div className="admin-service-list">
          {[
            "Identity & access",
            "Workspace APIs",
            "AI model providers",
            "Knowledge ingestion",
            "Channel delivery",
          ].map((s) => (
            <div key={s}>
              <Network />
              <span>{s}</span>
              <span className="status-pill planned">Not monitored</span>
            </div>
          ))}
        </div>
      </section>
      <section className="admin-section">
        <h2>Attention & recent activity</h2>
        <div className="admin-summary-grid">
          {[
            {
              title: "Audit activity",
              path: "/admin/audit",
              text: "Requires verified platform access",
            },
            {
              title: "Errors to investigate",
              path: "/admin/errors",
              text: "Requires verified platform access",
            },
            {
              title: "Support activity",
              path: "/admin/support",
              text: "Requires verified platform access",
            },
          ].map((i) => (
            <Link to={i.path} key={i.path}>
              <h3>{i.title}</h3>
              <p>{i.text}</p>
              <ArrowUpRight />
            </Link>
          ))}
        </div>
      </section>
    </>
  );
}
export function AdminTable({
  definition,
  records = [],
}: {
  definition: TableDefinition;
  records?: AdminRecord[];
}) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState(definition.filters[0] ?? "");
  const hasRecords = records.length > 0;
  const visible = records.filter(
    (r) =>
      (!search || (r.cells[0] ?? "").toLowerCase().includes(search.trim().toLowerCase())) &&
      (filter === definition.filters[0] || r.status === filter),
  );
  return (
    <section className="admin-section">
      <p className="admin-table-summary">{definition.summary}</p>
      <div className="admin-table-toolbar">
        <label className="admin-search">
          <Search />
          <input
            aria-label="Search records"
            value={search}
            disabled={!hasRecords}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={hasRecords ? "Search records" : "Search available once records load"}
          />
        </label>
        <label className="admin-filter">
          <span>{definition.filterLabel}</span>
          <select value={filter} disabled={!hasRecords} onChange={(e) => setFilter(e.target.value)}>
            {definition.filters.map((f) => (
              <option key={f}>{f}</option>
            ))}
          </select>
        </label>
        <span
          className="admin-export"
          title="Export needs the records service, which is not connected."
        >
          <Button disabled variant="outline">
            Export unavailable
          </Button>
        </span>
      </div>
      <div className="admin-table-scroll" tabIndex={0} aria-label="Records table">
        <table>
          <thead>
            <tr>
              {definition.columns.map((c) => (
                <th key={c} scope="col">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((r) => (
              <tr key={r.id}>
                {r.cells.map((cell, i) => (
                  <td key={i} data-label={definition.columns[i]}>
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {visible.length === 0 && (
          <div className="admin-empty">
            <LockKeyhole />
            <h3>{hasRecords ? "No records match these filters" : "No records loaded"}</h3>
            <p>
              {hasRecords ? "No loaded record matches your search or filter." : definition.text}
            </p>
            <span>
              {hasRecords ? "Clear the search or filter to see more." : "Admin access is required."}
            </span>
          </div>
        )}
      </div>
      <div className="admin-pagination">
        <span>
          {hasRecords
            ? `${visible.length} of ${records.length} records shown`
            : "No records loaded · Data source not connected"}
        </span>
        <div>
          <Button variant="outline" size="icon" disabled aria-label="Previous page">
            <ChevronLeft />
          </Button>
          <Button variant="outline" size="icon" disabled aria-label="Next page">
            <ChevronRight />
          </Button>
        </div>
      </div>
    </section>
  );
}
export function AdminProducts() {
  return (
    <section className="admin-section">
      <h2>Central product registry</h2>
      <p>
        Public portfolio labels only. Visibility, release management and entitlement changes require
        authorized services.
      </p>
      <div className="admin-table-scroll" tabIndex={0} aria-label="Product registry">
        <table>
          <thead>
            <tr>
              <th scope="col">Product</th>
              <th scope="col">Portfolio status</th>
              <th scope="col">Workspace visibility</th>
              <th scope="col">Management</th>
            </tr>
          </thead>
          <tbody>
            {products.map((p) => (
              <tr key={p.slug}>
                <td data-label="Product">
                  <strong>{p.name}</strong>
                  <small>{p.capabilities.join(" · ")}</small>
                </td>
                <td data-label="Portfolio status">
                  <span className={`status-pill ${p.slug === "chat" ? "" : "planned"}`}>
                    {p.status}
                  </span>
                </td>
                <td data-label="Workspace visibility">Service verification required</td>
                <td data-label="Management">
                  <Button disabled variant="outline" size="sm">
                    Configure
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
export function AdminOperations({ slug }: { slug: string }) {
  const services =
    slug === "ai-models"
      ? [
          "Model provider configuration",
          "Provider authorization",
          "Model routing",
          "Evaluation results",
        ]
      : slug === "infrastructure"
        ? ["API services", "Knowledge queues", "Storage services", "Background jobs"]
        : ["API request volume", "Response latency", "Provider failures", "Queue health"];
  return (
    <>
      <div className="admin-metrics">
        {services.map((s) => (
          <article key={s}>
            <div>
              <span>{s}</span>
              <Activity />
            </div>
            <strong>—</strong>
            <p>Authorized telemetry unavailable</p>
          </article>
        ))}
      </div>
      <section className="admin-section">
        <h2>{slug === "ai-models" ? "Provider configuration" : "Service observability"}</h2>
        <div className="admin-service-list">
          {services.map((s) => (
            <div key={s}>
              <Network />
              <span>{s}</span>
              <span className="status-pill planned">Not connected</span>
            </div>
          ))}
        </div>
      </section>
      <section className="admin-section">
        <h2>{slug === "ai-models" ? "Evaluation history" : "Incident timeline"}</h2>
        <div className="admin-telemetry-empty">
          <ChartNoAxesCombined />
          <p>
            No verified telemetry available. Metrics and charts appear only after the monitoring
            service is connected.
          </p>
        </div>
      </section>
    </>
  );
}
export function AdminSecurity() {
  return (
    <>
      <section className="admin-section">
        <h2>Separate authorization scopes</h2>
        <div className="admin-scope-grid">
          <div>
            <ShieldCheck />
            <h3>Platform roles</h3>
            <p>Internal platform operations</p>
            <ul>
              {["super_admin", "admin", "manager", "user"].map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </div>
          <div>
            <Users />
            <h3>Organization roles</h3>
            <p>Workspace membership and collaboration</p>
            <ul>
              {["owner", "admin", "member", "viewer"].map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </div>
        </div>
        <p>
          Role assignments are not loaded or editable here. Platform authorization remains
          authoritative in the existing PostgreSQL service, mapped through the verified account
          identity.
        </p>
      </section>
      <AdminTable
        definition={{
          columns: ["Security event", "Actor", "Scope", "Result", "Time"],
          summary: "Sign-ins, permission changes and sessions that need review.",
          text: "Verified security and privileged-access history is not connected.",
          filterLabel: "Event type",
          filters: ["All events", "Privileged access", "Role changes", "Session events"],
        }}
      />
    </>
  );
}
export function AdminControls({ entitlements }: { entitlements: boolean }) {
  return (
    <section className="admin-section">
      <h2>{entitlements ? "Workspace product entitlements" : "Product feature configuration"}</h2>
      <p>
        {entitlements
          ? "Entitlements must be read and enforced by authorized services, never inferred from a public product status."
          : "Flag values require an authoritative configuration service. No preview toggle can change production behavior."}
      </p>
      <div className="admin-table-scroll" tabIndex={0} aria-label="Product controls">
        <table>
          <thead>
            <tr>
              <th scope="col">Product</th>
              <th scope="col">{entitlements ? "Workspace scope" : "Configuration"}</th>
              <th scope="col">Status</th>
              <th scope="col">Action</th>
            </tr>
          </thead>
          <tbody>
            {products.map((p) => (
              <tr key={p.slug}>
                <td data-label="Product">{p.name}</td>
                <td data-label={entitlements ? "Workspace scope" : "Configuration"}>Not loaded</td>
                <td data-label="Status">Access required</td>
                <td data-label="Action">
                  <Button variant="outline" size="sm" disabled>
                    {entitlements ? "Manage access" : "Edit flags"}
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
// Destructive actions open a confirmation that names the consequence. Cancel is the first
// focusable control, so Radix focuses it when the dialog opens. The confirm button stays
// disabled while no authorized service exists, so nothing is reported as changed.
export function ConfirmDestructiveAction({
  trigger,
  title,
  consequence,
  confirmLabel,
}: {
  trigger: string;
  title: string;
  consequence: string;
  confirmLabel: string;
}) {
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button variant="outline" className="admin-danger-trigger">
          {trigger}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{consequence}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction disabled>{confirmLabel}</AlertDialogAction>
        </AlertDialogFooter>
        <p className="admin-danger-note">
          Not available in this preview. Nothing has been changed.
        </p>
      </AlertDialogContent>
    </AlertDialog>
  );
}
export function AdminDetails({ organization }: { organization: boolean }) {
  return (
    <>
      <section className="admin-section">
        <h2>{organization ? "Organization information" : "Account information"}</h2>
        <div className="admin-details-grid">
          {(organization
            ? ["Organization", "Workspaces", "Access", "Active products"]
            : ["Identity", "Platform role", "Account status", "Organization memberships"]
          ).map((s) => (
            <div key={s}>
              <span>{s}</span>
              <strong>Private · Not loaded</strong>
            </div>
          ))}
        </div>
        <div className="admin-danger-actions">
          {organization ? (
            <ConfirmDestructiveAction
              trigger="Archive organization"
              title="Archive this organization?"
              consequence="Archiving hides its workspaces and stops new member sign-ins. Its records are kept. The organization service is not connected, so this would not change anything here."
              confirmLabel="Archive organization"
            />
          ) : (
            <>
              <ConfirmDestructiveAction
                trigger="Suspend account"
                title="Suspend this account?"
                consequence="Suspending blocks sign-in and ends active sessions in every organization. The account and its data are kept. The identity service is not connected, so this would not change anything here."
                confirmLabel="Suspend account"
              />
              <ConfirmDestructiveAction
                trigger="Sign out everywhere"
                title="Sign this account out everywhere?"
                consequence="The user is signed out of all devices right away and must sign in again with an email code. The identity service is not connected, so this would not change anything here."
                confirmLabel="Sign out everywhere"
              />
            </>
          )}
        </div>
      </section>
      <AdminTable
        definition={{
          columns: ["Activity", "Actor", "Scope", "Time"],
          summary: "Recent changes and sign-ins for this record.",
          text: "Details and activity require authorized access to this record. No personal or organizational data is exposed.",
          filterLabel: "Activity type",
          filters: ["All activity", "Membership", "Access", "Configuration"],
        }}
      />
    </>
  );
}
export function AdminSettings() {
  return (
    <section className="admin-section">
      <h2>Platform configuration</h2>
      <p>
        Settings are read-only unavailable states until an authorized configuration service is
        connected.
      </p>
      <div className="admin-settings-grid">
        {[
          "Identity configuration",
          "Workspace defaults",
          "Model routing",
          "Notifications",
          "Security policy",
          "Environment settings",
        ].map((s) => (
          <div key={s}>
            <Settings />
            <div>
              <h3>{s}</h3>
              <p>Current values not loaded</p>
            </div>
            <Button variant="outline" disabled size="sm">
              Edit
            </Button>
          </div>
        ))}
      </div>
    </section>
  );
}
