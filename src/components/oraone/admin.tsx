import { useEffect, useState, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import {
  ArrowRight,
  ArrowUpRight,
  ChevronRight,
  LockKeyhole,
  Menu,
  ShieldCheck,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Brand } from "./shell";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { useAdminAccess } from "@/lib/admin-access";
import {
  AdminLiveAiUsage,
  AdminLiveAudit,
  AdminLiveAutomation,
  AdminLiveBackups,
  AdminLiveConsoleMonitoring,
  AdminLiveLegal,
  AdminLiveSlo,
  AdminLiveBilling,
  AdminLiveEntitlements,
  AdminLiveErrors,
  AdminLiveFeatureFlags,
  AdminLiveInfrastructure,
  AdminLiveOrganizationDetail,
  AdminLiveOrganizations,
  AdminLiveOverview,
  AdminLiveProducts,
  AdminLiveSecurity,
  AdminLiveSupport,
  AdminLiveUsage,
  AdminNeedsSetup,
} from "./admin-live";
import { AdminAutomationRunsPanel } from "./admin-automation-runs";
import { AdminLiveInvoices } from "./admin-invoices";
import "./admin.css";
import { sections, tableDefinitions } from "./admin-sections";
import {
  AdminControls,
  AdminDetails,
  AdminOperations,
  AdminOverview,
  AdminProducts,
  AdminSecurity,
  AdminSettings,
  AdminTable,
} from "./admin-panels";

export function AdminPage({
  title,
  pagePath,
  recordId,
  children,
}: {
  title: string;
  pagePath: string;
  /** Record identifier for detail pages (organization or user id). */
  recordId?: string;
  /** Live panel supplied by the route (configuration, analytics, logs, beta flags). */
  children?: ReactNode;
}) {
  const access = useAdminAccess();
  const verified = access.mode === "verified";
  const [mobile, setMobile] = useState(false);
  useEffect(() => {
    if (!mobile) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobile(false);
    };
    document.addEventListener("keydown", close);
    return () => {
      document.body.style.overflow = previous;
      document.removeEventListener("keydown", close);
    };
  }, [mobile]);
  const slug = pagePath.split("/")[2] || "overview";
  const detail = pagePath.split("/").length > 3;
  const sidebar = (
    <aside className={`admin-sidebar ${mobile ? "admin-sidebar-open" : ""}`}>
      <Link to="/" aria-label="OraOne home">
        <Brand />
      </Link>
      <span className="admin-label">PLATFORM ADMINISTRATION</span>
      <div className="admin-environment">
        {verified ? <ShieldCheck /> : <LockKeyhole />}
        <div>
          {verified ? (
            <>
              Verified platform access
              <small>
                {access.platformRole} · {access.email}
              </small>
            </>
          ) : (
            <>
              Restricted preview<small>Access not verified</small>
            </>
          )}
        </div>
      </div>
      <nav aria-label="Platform administration">
        {sections.map((s, i) => (
          <div key={s.path}>
            {(i === 0 || sections[i - 1]?.group !== s.group) && <h3>{s.group}</h3>}
            <Link
              to={s.path}
              className={
                (s.path === "/admin" ? pagePath === s.path : pagePath.startsWith(s.path))
                  ? "admin-nav-current"
                  : ""
              }
              aria-current={
                (s.path === "/admin" ? pagePath === s.path : pagePath.startsWith(s.path))
                  ? "page"
                  : undefined
              }
              onClick={() => setMobile(false)}
            >
              <s.icon />
              {s.name}
            </Link>
          </div>
        ))}
      </nav>
      <Button asChild variant="topbar">
        <Link to="/studio">
          Customer workspace
          <ArrowUpRight />
        </Link>
      </Button>
      <div className="admin-sidebar-foot">
        <strong>Admin Console</strong>
        Internal Operations
      </div>
    </aside>
  );
  return (
    <div className="phase-admin">
      <a href="#admin-content" className="skip-content">
        Skip to administration content
      </a>
      <div className="hidden md:contents">{sidebar}</div>
      <Dialog open={mobile} onOpenChange={setMobile}>
        <DialogContent className="translate-x-0 translate-y-0 mobile-navigation-dialog admin-navigation-dialog">
          <DialogTitle>Platform administration</DialogTitle>
          <DialogDescription className="sr-only">
            Administration destinations. Verified access is required for private operations.
          </DialogDescription>
          {sidebar}
        </DialogContent>
      </Dialog>
      <div className="admin-main">
        <header>
          <div>
            <Button
              variant="ghost"
              size="icon"
              className="admin-mobile-toggle"
              aria-label={
                mobile ? "Close administration navigation" : "Open administration navigation"
              }
              aria-expanded={mobile}
              onClick={() => setMobile(!mobile)}
            >
              {mobile ? <X /> : <Menu />}
            </Button>
            <span>Admin Console</span>
            <ChevronRight />
            <strong>{title}</strong>
          </div>
          <span className="admin-access-state">
            {verified ? <ShieldCheck /> : <LockKeyhole />}
            {verified ? `Verified · ${access.platformRole}` : "Unverified access"}
          </span>
        </header>
        <main id="admin-content" tabIndex={-1}>
          <nav className="marketing-breadcrumb" aria-label="Breadcrumb">
            <Link to="/admin">Admin</Link>
            <span>/</span>
            <span>{title}</span>
          </nav>
          <div className="admin-page-heading">
            <div>
              <h1>{title}</h1>
              <p>{adminDescription(slug, detail, verified)}</p>
            </div>
            <Button asChild variant="outline">
              <Link to="/admin/monitoring">
                <SlidersHorizontal />
                System health
              </Link>
            </Button>
          </div>
          {!verified && (
            <div className="admin-access-notice">
              <ShieldCheck />
              <div>
                <strong>Authorized platform access required</strong>
                <p>
                  Private records and management tools stay locked until your account and platform
                  role are verified.
                </p>
              </div>
              <Button asChild variant="outline">
                <Link to="/auth/sign-in">
                  Sign in
                  <ArrowRight />
                </Link>
              </Button>
            </div>
          )}
          {verified ? (
            <AdminLiveBody slug={slug} detail={detail} recordId={recordId}>
              {children}
            </AdminLiveBody>
          ) : children ? (
            <AdminNeedsSetup
              title="Live panel disabled in design preview"
              text="This page loads real platform data for verified administrators. The design preview never calls the API, so nothing is loaded or changed here."
            />
          ) : ["billing", "subscriptions"].includes(slug) ? (
            <section className="admin-section">
              <h2>Billing is off during the free beta</h2>
              <p>
                No cards, prices or invoices are active today. Plans are organised by features only,
                and no payment method is required. Actual consumption requires authorized metering.
              </p>
              {tableDefinitions["usage"] && <AdminTable definition={tableDefinitions["usage"]} />}
            </section>
          ) : detail ? (
            <AdminDetails organization={slug === "organizations"} />
          ) : slug === "overview" ? (
            <AdminOverview />
          ) : slug === "products" ? (
            <AdminProducts />
          ) : tableDefinitions[slug] ? (
            <AdminTable definition={tableDefinitions[slug]} />
          ) : [
              "monitoring",
              "infrastructure",
              "ai-models",
              "automation",
              "backups",
              "legal",
            ].includes(slug) ? (
            <AdminOperations slug={slug} />
          ) : slug === "security" ? (
            <AdminSecurity />
          ) : slug === "feature-flags" || slug === "entitlements" ? (
            <AdminControls entitlements={slug === "entitlements"} />
          ) : (
            <AdminSettings />
          )}
        </main>
        <footer>
          {verified
            ? "OraOne platform administration · Live data where an API exists; pages without one say so"
            : "OraOne platform administration · Frontend preview · No privileged access"}
        </footer>
      </div>
    </div>
  );
}

// Stitch board subtitles (seq 56-61), kept honest for the locked preview.
function adminDescription(slug: string, detail: boolean, verified: boolean): string {
  if (detail && !verified)
    return "Membership, access and activity details remain private until authorization is verified.";
  const map: Record<string, string> = {
    overview: "Daily snapshot across Indian local business workspaces.",
    organizations: "Local businesses using OraOne.",
    users: "Owners and team members across workspaces.",
    products: "Manage live and roadmap front desk channels.",
    beta: "Beta feature flags for organisations and testers. Sign-up is open — there is no approval queue.",
    entitlements: "What each workspace can use today.",
    "feature-flags": "Platform-wide toggles and rollouts.",
    billing: "Free beta — billing is off.",
    subscriptions: "Free-beta workspaces (no amounts).",
    usage: "Sample website chat and lead activity by workspace.",
    support: "Active requests from local business workspaces.",
    errors: "Recent workspace and channel issues.",
    "ai-models": "Active reply models for Website AI Chat.",
    analytics: "Website chat and lead activity (sample).",
    audit: "Recent operator and owner actions.",
    config: "Core platform settings.",
    infrastructure: "Core services.",
    logs: "Recent platform events.",
    monitoring: "Health, error rate against the 0.5% target, and recorded server errors.",
    automation: "Customer workflows and runs across organizations.",
    backups: "Backup visibility and restore-drill status.",
    legal: "Live privacy, terms, cookie, refund and security pages.",
    security: "Passwordless sign-in and access rules.",
    settings: "Internal console preferences.",
  };
  return map[slug] ?? "Review this area across the OraOne platform.";
}

// Verified console body: live panels where the backend has a platform-admin
// endpoint, an honest needs-setup state where it does not. Route-supplied
// children (configuration, analytics, logs, beta flags) render as-is; those
// panels enforce their own stricter role checks server-side.
function AdminLiveBody({
  slug,
  detail,
  recordId,
  children,
}: {
  slug: string;
  detail: boolean;
  recordId?: string | undefined;
  children?: ReactNode;
}) {
  if (children) return <>{children}</>;
  if (detail && slug === "organizations")
    return recordId ? (
      <AdminLiveOrganizationDetail organizationId={recordId} />
    ) : (
      <AdminNeedsSetup
        title="Organization details"
        text="No organization was selected. Open one from the organizations list."
        linkTo="/admin/organizations"
        linkLabel="Open organizations"
      />
    );
  if (detail)
    return (
      <AdminNeedsSetup
        title="User details"
        text="The platform user directory is on the Users page, but there is no per-user detail endpoint yet, so individual account details, suspension and sign-out controls are not available here. Nothing is simulated."
        linkTo="/admin/organizations"
        linkLabel="Open organizations"
      />
    );
  switch (slug) {
    case "overview":
      return <AdminLiveOverview />;
    case "organizations":
      return <AdminLiveOrganizations />;
    case "audit":
      return <AdminLiveAudit />;
    case "usage":
      return <AdminLiveUsage />;
    case "billing":
    case "subscriptions":
      return (
        <>
          <AdminLiveBilling />
          <AdminLiveInvoices />
        </>
      );
    case "security":
      return <AdminLiveSecurity />;
    case "infrastructure":
      return <AdminLiveInfrastructure />;
    case "monitoring":
      return (
        <>
          <AdminLiveConsoleMonitoring />
          <AdminLiveSlo />
        </>
      );
    case "errors":
      return <AdminLiveErrors />;
    case "products":
      return <AdminLiveProducts />;
    case "entitlements":
      return <AdminLiveEntitlements />;
    case "feature-flags":
      return <AdminLiveFeatureFlags />;
    case "users":
      return (
        <AdminNeedsSetup
          title="Users"
          text="User records are listed on the Users page. Role changes and suspension are not offered in this console. Registered-user totals are on the overview, and organization members are listed on each organization page."
          linkTo="/admin/organizations"
          linkLabel="Open organizations"
        />
      );
    case "support":
      return <AdminLiveSupport />;
    case "ai-models":
      return <AdminLiveAiUsage />;
    case "automation":
      return (
        <>
          <AdminLiveAutomation />
          <AdminAutomationRunsPanel />
        </>
      );
    case "backups":
      return <AdminLiveBackups />;
    case "legal":
      return <AdminLiveLegal />;
    case "settings":
      return (
        <AdminNeedsSetup
          title="Platform settings"
          text="Platform configuration is managed in the configuration console (super-admin only). There is no separate settings API yet."
          linkTo="/admin/config"
          linkLabel="Open configuration"
        />
      );
    default:
      return (
        <AdminNeedsSetup
          title="Not connected yet"
          text="This page has no platform API endpoint yet, so nothing is shown or simulated here."
        />
      );
  }
}
