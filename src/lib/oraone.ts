import routeManifest from "./route-manifest.json";
import { SITE_URL } from "./site";

/**
 * Products offered by this application. OraOne Product 1 (AI Chat) is the only
 * product in this repository. Other products are planned and have no routes here.
 */
export const products = [
  {
    slug: "chat",
    name: "OraOne AI Chat Platform",
    short: "AI Chat",
    status: "Current product",
    description: "Build, train and manage website assistants that put your knowledge to work.",
    capabilities: [
      "Website assistants",
      "Knowledge connections",
      "Conversation inbox",
      "Widget customization",
    ],
  },
] as const;

export function isIndexablePath(path: string) {
  return (
    !/^\/(app|admin|auth|onboarding|studio)(\/|$)/.test(path) &&
    ![
      "/reset-password",
      "/privacy",
      "/terms",
      "/cookies",
      "/acceptable-use",
      "/refund-policy",
    ].includes(path)
  );
}

export function pageHead(title: string, routePath?: string) {
  const normalizedTitle = title.split(" · ")[0] || title;
  const entry = routeManifest.find((r) => r.title === normalizedTitle);
  const path = routePath || (title.startsWith("OraOne —") ? "/" : entry?.path);
  const publicPage = path ? isIndexablePath(path) : false;
  const description = title.startsWith("OraOne —")
    ? "Explore OraOne: AI assistants, business knowledge and customer conversations in one connected workspace. View the sample experience and product roadmap."
    : `${normalizedTitle} with OraOne. ${entry?.family === "public" ? "Explore business-aware AI assistants, customer communication and the connected product vision." : "Review the OraOne workspace preview. Live operations require verified access and connected services."}`;
  const pageTitle = title.startsWith("OraOne —") ? title : `${title} · OraOne`;
  const url = path && !path.includes("$") ? `${SITE_URL}${path}` : undefined;
  return {
    meta: [
      { title: pageTitle },
      { name: "description", content: description },
      { property: "og:title", content: pageTitle },
      { property: "og:description", content: description },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
      { name: "twitter:title", content: pageTitle },
      { name: "twitter:description", content: description },
      { name: "robots", content: publicPage ? "index, follow" : "noindex, follow" },
      ...(url ? [{ property: "og:url", content: url }] : []),
    ],
    links: url ? [{ rel: "canonical", href: url }] : [],
  };
}

export const demoCustomers = [
  {
    id: "olivia",
    name: "Sample customer A",
    initials: "OR",
    email: "olivia@sample.invalid",
    company: "Layers",
    status: "Customer",
    channel: "Website",
    date: "Today, 10:42 AM",
  },
  {
    id: "phoenix",
    name: "Sample customer B",
    initials: "PB",
    email: "phoenix@sample.invalid",
    company: "Sisyphus",
    status: "Qualified",
    channel: "Website",
    date: "Today, 10:18 AM",
  },
  {
    id: "lana",
    name: "Sample customer C",
    initials: "LS",
    email: "lana@sample.invalid",
    company: "Catalog",
    status: "New lead",
    channel: "Website",
    date: "Today, 9:56 AM",
  },
  {
    id: "demi",
    name: "Sample customer D",
    initials: "DW",
    email: "demi@sample.invalid",
    company: "Circooles",
    status: "Customer",
    channel: "Website",
    date: "Yesterday",
  },
  {
    id: "drew",
    name: "Sample customer E",
    initials: "DC",
    email: "drew@sample.invalid",
    company: "Hourglass",
    status: "Qualified",
    channel: "Website",
    date: "Yesterday",
  },
];

export const demoConversations = [
  {
    id: "olivia",
    name: "Sample customer A",
    initials: "OR",
    subject: "A question about the enterprise plan",
    preview: "Could you help me understand the onboarding process?",
    time: "2m",
    status: "Needs attention",
    unread: true,
  },
  {
    id: "phoenix",
    name: "Sample customer B",
    initials: "PB",
    subject: "Getting started with an assistant",
    preview: "Thanks, that answers my question!",
    time: "14m",
    status: "Resolved",
    unread: false,
  },
  {
    id: "lana",
    name: "Sample customer C",
    initials: "LS",
    subject: "Connecting our knowledge base",
    preview: "Can I import content from our website?",
    time: "28m",
    status: "Open",
    unread: true,
  },
  {
    id: "demi",
    name: "Sample customer D",
    initials: "DW",
    subject: "Widget customization options",
    preview: "I would like to match our brand colors.",
    time: "1h",
    status: "Open",
    unread: false,
  },
  {
    id: "drew",
    name: "Sample customer E",
    initials: "DC",
    subject: "Thank you for your help",
    preview: "Everything is working well now.",
    time: "2h",
    status: "Resolved",
    unread: false,
  },
];

export const sampleWorkspaceName = "Acme Corporation";
export const accessPolicy = { freeForEveryone: true, paymentsEnabled: false } as const;
export const recoveryPath = "/auth/sign-in";
export function isWorkspaceDestinationActive(path: string, destination: string) {
  const normalized = path.replace(/\/$/, "");
  return destination === "/app"
    ? normalized === destination
    : normalized === destination || normalized.startsWith(destination + "/");
}

export const demoAssistants = [
  { id: "support", name: "Customer Support", sources: 142 },
  { id: "sales", name: "Sales Assistant", sources: 28 },
  { id: "onboarding", name: "Onboarding Assistant", sources: 12 },
];

export const demoKnowledgeSources = [
  {
    name: "Acme Help Center",
    type: "Website",
    url: "help.sample.invalid",
    size: "84 pages",
    status: "Sample source",
  },
  {
    name: "Product documentation",
    type: "Website",
    url: "docs.sample.invalid",
    size: "58 pages",
    status: "Sample source",
  },
  {
    name: "Customer support handbook.pdf",
    type: "Document",
    url: "PDF document",
    size: "2.4 MB",
    status: "Sample source",
  },
  {
    name: "Product FAQs.pdf",
    type: "Document",
    url: "PDF document",
    size: "840 KB",
    status: "Needs review",
  },
] as const;

/**
 * Sample workspace figures. The daily rows below are the single seed; every
 * total, rate and label shown in the sample workspace is derived from them
 * (or from the loaded sample records above), so dashboard, inbox and
 * analytics can never disagree. Labels are the last seven days relative to
 * today, never a fixed historical week.
 */
const sampleDailySeed = [
  { conversations: 1250, resolved: 900 },
  { conversations: 1680, resolved: 1220 },
  { conversations: 1390, resolved: 1090 },
  { conversations: 1930, resolved: 1420 },
  { conversations: 1740, resolved: 1360 },
  { conversations: 2210, resolved: 1620 },
  { conversations: 2286, resolved: 2178 },
] as const;

export function sampleDailyActivity(now = new Date()) {
  return sampleDailySeed.map((row, index) => {
    const date = new Date(now);
    date.setDate(now.getDate() - (sampleDailySeed.length - 1 - index));
    return {
      ...row,
      day: date.toLocaleDateString("en-GB", { day: "numeric", month: "short" }),
    };
  });
}

const sampleQualifiedLeads = 326;
const sampleLeadsSentToCrm = 48;
const sampleAppointments = 94;
const sampleAppointmentsViaChat = 77;

export const sampleMetrics = (() => {
  const conversations = sampleDailySeed.reduce((sum, row) => sum + row.conversations, 0);
  const answeredByAi = sampleDailySeed.reduce((sum, row) => sum + row.resolved, 0);
  return {
    conversations,
    answeredByAi,
    answeredByAiPercent: (answeredByAi / conversations) * 100,
    qualifiedLeads: sampleQualifiedLeads,
    qualifiedLeadPercent: (sampleQualifiedLeads / conversations) * 100,
    leadsSentToCrm: sampleLeadsSentToCrm,
    appointments: sampleAppointments,
    appointmentsViaChatPercent: (sampleAppointmentsViaChat / sampleAppointments) * 100,
    awaitingPerson: demoConversations.filter((c) => c.status !== "Resolved").length,
    unreadConversations: demoConversations.filter((c) => c.unread).length,
    sampleConversations: demoConversations.length,
    sampleCustomers: demoCustomers.length,
    leadsNeedingFollowUp: demoCustomers.filter((c) => c.status !== "Customer").length,
    assistantsToReview: demoAssistants.length,
    connectionsNeedingAttention: 1,
    attentionItems: [
      demoConversations.some((c) => c.status !== "Resolved"),
      demoAssistants.length > 0,
      demoCustomers.some((c) => c.status !== "Customer"),
      true,
    ].filter(Boolean).length,
    knowledgeSources: demoAssistants.find((a) => a.id === "support")?.sources ?? 0,
    knowledgeDocuments: demoKnowledgeSources.filter((s) => s.type === "Document").length,
    knowledgeWebsites: demoKnowledgeSources.filter((s) => s.type === "Website").length,
  };
})();

export function formatSampleNumber(value: number) {
  return value.toLocaleString("en-IN");
}

export function formatSamplePercent(value: number) {
  return `${value.toFixed(1)}%`;
}

export function visibleConversationId(id: string | undefined, filter: string, query: string) {
  const rows = demoConversations.filter(
    (c) =>
      (filter === "All conversations" || c.status === filter) &&
      (c.name + " " + c.preview).toLowerCase().includes(query.toLowerCase()),
  );
  return rows.find((c) => c.id === id)?.id ?? rows[0]?.id;
}
