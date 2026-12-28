import {
  Activity,
  Building2,
  ChartNoAxesCombined,
  CreditCard,
  DatabaseBackup,
  FileText,
  Flag,
  KeyRound,
  Layers,
  Network,
  Settings,
  Scale,
  ShieldCheck,
  SlidersHorizontal,
  Users,
  Workflow,
} from "lucide-react";

export const sections = [
  { name: "Dashboard", path: "/admin", icon: Layers, group: "PLATFORM" },
  { name: "Users", path: "/admin/users", icon: Users, group: "PLATFORM" },
  { name: "Organisations", path: "/admin/organizations", icon: Building2, group: "PLATFORM" },
  { name: "Products & Beta", path: "/admin/products", icon: Layers, group: "PLATFORM" },
  { name: "Subscriptions", path: "/admin/subscriptions", icon: CreditCard, group: "COMMERCIAL" },
  { name: "Billing & Usage", path: "/admin/billing", icon: CreditCard, group: "COMMERCIAL" },
  { name: "Usage", path: "/admin/usage", icon: ChartNoAxesCombined, group: "COMMERCIAL" },
  { name: "AI Models", path: "/admin/ai-models", icon: Network, group: "OPERATIONS" },
  {
    name: "Infrastructure Status",
    path: "/admin/infrastructure",
    icon: Network,
    group: "OPERATIONS",
  },
  { name: "Monitoring Health", path: "/admin/monitoring", icon: Activity, group: "OPERATIONS" },
  { name: "Errors & Alerts", path: "/admin/errors", icon: Activity, group: "OPERATIONS" },
  { name: "System Logs", path: "/admin/logs", icon: FileText, group: "OPERATIONS" },
  {
    name: "Platform Analytics",
    path: "/admin/analytics",
    icon: ChartNoAxesCombined,
    group: "OPERATIONS",
  },
  { name: "Audit Log", path: "/admin/audit", icon: FileText, group: "OPERATIONS" },
  { name: "Support Queue", path: "/admin/support", icon: Users, group: "OPERATIONS" },
  { name: "Automation", path: "/admin/automation", icon: Workflow, group: "OPERATIONS" },
  { name: "Backups", path: "/admin/backups", icon: DatabaseBackup, group: "OPERATIONS" },
  { name: "Feature Flags", path: "/admin/feature-flags", icon: Flag, group: "CONTROL" },
  { name: "Beta Feature Flags", path: "/admin/beta", icon: Flag, group: "CONTROL" },
  { name: "Entitlements", path: "/admin/entitlements", icon: KeyRound, group: "CONTROL" },
  { name: "Security Controls", path: "/admin/security", icon: ShieldCheck, group: "CONTROL" },
  { name: "Legal & Privacy", path: "/admin/legal", icon: Scale, group: "CONTROL" },
  { name: "Admin Settings", path: "/admin/settings", icon: Settings, group: "CONTROL" },
  { name: "System Config", path: "/admin/config", icon: SlidersHorizontal, group: "CONTROL" },
];

export type TableDefinition = {
  columns: string[];
  summary: string;
  text: string;
  filterLabel: string;
  filters: string[];
};

// A loaded row. cells line up with the table columns; cells[0] is the identifier and
// status (when present) is matched against the active filter option.
export type AdminRecord = { id: string; cells: string[]; status?: string };

export const tableDefinitions: Record<string, TableDefinition> = {
  users: {
    columns: ["User", "Role", "Organisation", "Status", "Last activity"],
    summary: "Owners and team members across workspaces.",
    text: "User records require verified platform access and the identity directory service.",
    filterLabel: "Account status",
    filters: ["All statuses", "Active", "Suspended"],
  },
  organizations: {
    columns: ["Organisation", "Owner", "Workspaces", "Access", "Last activity"],
    summary: "Local businesses using OraOne.",
    text: "Organization records require server-verified platform access and organization APIs.",
    filterLabel: "Status",
    filters: ["All", "Active", "Free beta"],
  },
  subscriptions: {
    columns: ["Workspace", "Owner", "Plan", "Access", "Status"],
    summary: "Free-beta workspaces (no amounts). Billing is off.",
    text: "Subscription data and approved commercial plans are not connected.",
    filterLabel: "Status",
    filters: ["All", "Free beta", "Website Chat Live"],
  },
  billing: {
    columns: ["Invoice", "Organization", "Amount", "Payment status", "Issued"],
    summary: "Invoices and payments. No paid plans are offered in the current product.",
    text: "No invoices or transactions are available without a connected billing service.",
    filterLabel: "Payment status",
    filters: ["All statuses", "Paid", "Open", "Overdue"],
  },
  usage: {
    columns: ["Workspace", "Conversations", "Leads captured", "Channel", "Period"],
    summary: "Sample website chat and lead activity by workspace.",
    text: "Usage records require authorized metering APIs. No financial or consumption metrics are fabricated.",
    filterLabel: "Product",
    filters: ["All products", "AI Chat", "Other products"],
  },
  errors: {
    columns: ["Error", "Affected workspace", "Severity", "First seen", "Status"],
    summary: "Recent workspace and channel issues.",
    text: "Error events are unavailable until authorized observability services are connected.",
    filterLabel: "Severity",
    filters: ["All severities", "High", "Medium", "Low"],
  },
  audit: {
    columns: ["Event", "Actor", "Scope", "Action", "Time"],
    summary: "Recent operator and owner actions.",
    text: "Privileged activity requires a verified audit log service. No audit events are simulated.",
    filterLabel: "Action type",
    filters: ["All actions", "Identity", "Membership", "Configuration"],
  },
  support: {
    columns: ["Business", "Request", "Status", "Received"],
    summary: "Active requests from local business workspaces.",
    text: "The support inbox requires verified platform access. Requests are never shown in the design preview.",
    filterLabel: "Status",
    filters: ["All", "Open", "Waiting", "Resolved"],
  },
};
