import {
  Activity,
  Building2,
  ChartNoAxesCombined,
  CreditCard,
  FileText,
  Flag,
  KeyRound,
  Layers,
  Network,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Users,
} from "lucide-react";
import { products } from "@/lib/oraone";

export const sections = [
  { name: "Overview", path: "/admin", icon: Layers, group: "PLATFORM" },
  { name: "Users", path: "/admin/users", icon: Users, group: "PLATFORM" },
  { name: "Organizations", path: "/admin/organizations", icon: Building2, group: "PLATFORM" },
  { name: "Products", path: "/admin/products", icon: Layers, group: "PLATFORM" },
  { name: "Free access", path: "/admin/subscriptions", icon: CreditCard, group: "COMMERCIAL" },
  { name: "Access & usage", path: "/admin/billing", icon: CreditCard, group: "COMMERCIAL" },
  { name: "Usage", path: "/admin/usage", icon: ChartNoAxesCombined, group: "COMMERCIAL" },
  { name: "AI providers", path: "/admin/ai-models", icon: Network, group: "OPERATIONS" },
  { name: "Infrastructure", path: "/admin/infrastructure", icon: Network, group: "OPERATIONS" },
  { name: "Monitoring", path: "/admin/monitoring", icon: Activity, group: "OPERATIONS" },
  { name: "Errors", path: "/admin/errors", icon: Activity, group: "OPERATIONS" },
  { name: "Logs", path: "/admin/logs", icon: FileText, group: "OPERATIONS" },
  { name: "Analytics", path: "/admin/analytics", icon: ChartNoAxesCombined, group: "OPERATIONS" },
  { name: "Audit logs", path: "/admin/audit", icon: FileText, group: "OPERATIONS" },
  { name: "Support", path: "/admin/support", icon: Users, group: "OPERATIONS" },
  { name: "Feature flags", path: "/admin/feature-flags", icon: Flag, group: "CONTROL" },
  { name: "Beta flags", path: "/admin/beta", icon: Flag, group: "CONTROL" },
  { name: "Entitlements", path: "/admin/entitlements", icon: KeyRound, group: "CONTROL" },
  { name: "Security", path: "/admin/security", icon: ShieldCheck, group: "CONTROL" },
  { name: "Settings", path: "/admin/settings", icon: Settings, group: "CONTROL" },
  { name: "Configuration", path: "/admin/config", icon: SlidersHorizontal, group: "CONTROL" },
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
    columns: ["User", "Platform role", "Account status", "Organizations", "Last activity"],
    summary: "Who can sign in and which organizations they belong to.",
    text: "User records require verified platform access and the identity directory service.",
    filterLabel: "Account status",
    filters: ["All statuses", "Active", "Suspended"],
  },
  organizations: {
    columns: ["Organization", "Workspaces", "Members", "Access", "Last activity"],
    summary: "Companies and teams that use OraOne, with their workspaces and members.",
    text: "Organization records require server-verified platform access and organization APIs.",
    filterLabel: "Status",
    filters: ["All organizations", "Active", "Archived"],
  },
  subscriptions: {
    columns: ["Organization", "Plan", "Status", "Billing period", "Renewal"],
    summary: "Which organizations have free access and when that access is reviewed.",
    text: "Subscription data and approved commercial plans are not connected.",
    filterLabel: "Status",
    filters: ["All statuses", "Active", "Past due", "Canceled"],
  },
  billing: {
    columns: ["Invoice", "Organization", "Amount", "Payment status", "Issued"],
    summary: "Invoices and payments. No paid plans are offered in the current product.",
    text: "No invoices or transactions are available without a connected billing service.",
    filterLabel: "Payment status",
    filters: ["All statuses", "Paid", "Open", "Overdue"],
  },
  usage: {
    columns: ["Workspace", "Product", "AI usage", "Amount used", "Period"],
    summary: "How much each workspace has used each product in the selected period.",
    text: "Usage records require authorized metering APIs. No financial or consumption metrics are fabricated.",
    filterLabel: "Product",
    filters: ["All products", "AI Chat", "Other products"],
  },
  errors: {
    columns: ["Error", "Service", "Severity", "Occurrences", "Last seen"],
    summary: "Problems the platform has reported that someone should look at.",
    text: "Error events are unavailable until authorized observability services are connected.",
    filterLabel: "Severity",
    filters: ["All severities", "Critical", "Warning", "Information"],
  },
  audit: {
    columns: ["Event", "Actor", "Scope", "Action", "Time"],
    summary: "A record of changes made by platform staff and organization admins.",
    text: "Privileged activity requires a verified audit log service. No audit events are simulated.",
    filterLabel: "Action type",
    filters: ["All actions", "Identity", "Membership", "Configuration"],
  },
  support: {
    columns: ["Received", "Type", "From", "Message"],
    summary: "Contact, demo and sales requests sent from the public site.",
    text: "The support inbox requires verified platform access. Requests are never shown in the design preview.",
    filterLabel: "Type",
    filters: ["All types", "Contact", "Demo", "Sales"],
  },
};
