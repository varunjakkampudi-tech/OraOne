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

/** Signed-in and account areas: never indexed, never given public social metadata. */
export function isPrivatePath(path: string) {
  return /^\/(app|admin|auth|onboarding|studio)(\/|$)/.test(path) || path === "/reset-password";
}

export function isIndexablePath(path: string) {
  return !isPrivatePath(path);
}

/**
 * Head titles aligned with each page's H1 (the content title in src/content).
 * Route files pass their older labels; this map is the single place that
 * reconciles them, including Indian-English spelling for the help centre.
 */
export const TITLE_BY_PATH: Record<string, string> = {
  "/about": "About — AI front desk for Indian businesses",
  "/acceptable-use": "Acceptable use — rules for using OraOne",
  "/changelog": "Changelog — what has changed in OraOne",
  "/compare": "Compare OraOne with AI chat and WhatsApp tools",
  "/contact": "Contact — ask about the free beta",
  "/cookies": "Cookie policy — essential cookies only",
  "/demo": "Sample demo",
  "/docs": "Documentation — setup, website install and API",
  "/docs/ai-chat": "Assistants and knowledge — OraOne docs",
  "/docs/api": "REST API — OraOne docs",
  "/docs/getting-started": "Quick start — OraOne docs",
  "/docs/integrations": "Add OraOne to your website — docs",
  "/docs/webhooks": "Webhooks — OraOne docs",
  "/features": "Features — website AI chat and lead capture",
  "/help": "Help centre",
  "/help/contact": "Contact support",
  "/integrations": "Integrations — what connects today, what is planned",
  "/platform": "Platform — assistant, inbox and human handover",
  "/pricing": "Pricing — free beta, no payment details",
  "/privacy": "Privacy policy — what OraOne collects and why",
  "/products": "Capabilities — AI Chat in free beta",
  "/products/ai-chat": "AI Chat — answers from your documents, leads in your inbox",
  "/refund-policy": "Refund policy — nothing charged in free beta",
  "/roadmap": "Roadmap — in development, planned and vision",
  "/security": "Security — how accounts and data are protected",
  "/solutions": "Solutions for Indian small businesses",
  "/solutions/customer-support": "Customer support — answers with human handover",
  "/solutions/lead-generation": "Lead generation — capture and score enquiries",
  "/solutions/sales": "Sales — qualify enquiries in website chat",
  "/solutions/small-business": "AI front desk for small businesses",
  "/status": "Status — free beta, no uptime claimed",
  "/terms": "Terms of service — free beta rules",
};

/** Short names for the intermediate level of nested public pages. */
const BREADCRUMB_PARENT_BY_PATH: Record<string, string> = {
  "/docs": "Documentation",
  "/help": "Help centre",
  "/products": "Capabilities",
  "/solutions": "Solutions",
};

/**
 * One honest, page-specific search/social description per indexable route.
 * Wording follows the page's own lead copy and the truthful wedge: website
 * AI chat + lead capture today, other channels roadmap, billing off.
 */
export const PAGE_DESCRIPTIONS: Record<string, string> = {
  "/": "OraOne is an AI front desk for Indian small businesses and startups: website chat that answers from your documents, cites sources and captures leads.",
  "/about":
    "OraOne is an AI front desk for Indian small businesses: answers from your business documents, with lead capture and a team inbox. Everything else is roadmap.",
  "/compare":
    "Compare OraOne with Intercom, Zendesk, Freshdesk, Crisp, Tidio, Chatbase, Wati, AiSensy and other AI chat tools for Indian businesses.",
  "/changelog":
    "What has changed in OraOne, release by release, in plain language — starting with the live free beta of website chat, lead capture and the team inbox.",
  "/contact":
    "Ask about OraOne or the free beta. Send the form, email founder@oraone.in, or sign up free with a one-time email code.",
  "/demo":
    "See how the OraOne assistant, team inbox and lead capture fit together, with clearly labelled example data.",
  "/docs":
    "OraOne guides: set up an assistant, add it to your website and connect your systems, step by step.",
  "/docs/ai-chat": "How OraOne assistants use your instructions and knowledge documents to answer.",
  "/docs/api":
    "Send a message to an OraOne assistant from your own server and receive the answer as JSON.",
  "/docs/getting-started":
    "Sign up free, create an assistant, add your documents, test its answers and add it to your website.",
  "/docs/integrations":
    "Three ways to add OraOne chat to a site: a script tag for any site, the browser SDK, or a React component.",
  "/docs/webhooks":
    "Receive OraOne events at your own HTTPS endpoint when something happens, with the available event names, delivery behaviour and retry limit explained.",
  "/features":
    "What the OraOne website chat assistant does today, what is still being built, and what is only on the roadmap — every feature with its real status.",
  "/help":
    "Find answers about OraOne in the help centre, from getting started and adding chat to your website to sign-in codes and contacting support.",
  "/help/contact":
    "Tell the OraOne team what went wrong and what you expected. Please do not include passwords or API keys.",
  "/integrations":
    "What connects to OraOne today and what is only planned. Nothing is a live integration unless it is labelled available.",
  "/platform":
    "How the OraOne pieces fit: an assistant answers first from your documents, and your team takes over when a person is needed.",
  "/pricing":
    "OraOne is in free beta. Paid plans are not available yet, there is no paid checkout, and no payment details are collected.",
  "/products":
    "The OraOne product available today: the website AI chat assistant, in free beta — sign up free with an email code. Everything else is labelled with its real status.",
  "/products/ai-chat":
    "The OraOne AI front desk: answers website visitors from your documents, shares the conversation with your team and captures every lead.",
  "/roadmap":
    "What is in development, what is planned and what is a long-term vision for OraOne. No dates are promised.",
  "/security":
    "How OraOne protects accounts and business information: passwordless sign-in, separation of business data, rate limits, and no certifications claimed yet.",
  "/solutions":
    "How businesses use an OraOne assistant day to day: support, lead generation, sales and small-business enquiries.",
  "/solutions/customer-support":
    "Your OraOne assistant answers from your help content and gives your team the conversations that need a person.",
  "/solutions/lead-generation":
    "The OraOne assistant asks the right questions, records the details and scores each lead for your team.",
  "/solutions/sales":
    "The OraOne assistant answers product questions from your material and records what each prospect needs.",
  "/solutions/small-business":
    "An AI front desk for Indian small businesses: set OraOne up with your own information and keep answering enquiries while you work.",
  "/privacy":
    "What information OraOne collects, why it is used, how long it is kept and how to export or delete it.",
  "/terms":
    "The rules for using OraOne during the free beta, including acceptable use, liability and governing law.",
  "/cookies": "The essential session and preference cookies OraOne uses, and why.",
  "/acceptable-use": "What you may and may not do with OraOne and assistants built with it.",
  "/refund-policy":
    "OraOne charges nothing during free beta; refund terms will be published before any paid plan.",
  "/status":
    "Beta status for OraOne AI Chat: what is in free-beta testing today, what is not published yet, and why no uptime or incident history is claimed.",
};

/**
 * Private pages stay noindex with no social metadata, but the description
 * still has to describe the page a person opened — sign-up must not read
 * "Sign in" in a browser tab preview or a shared link.
 */
const PRIVATE_PAGE_DESCRIPTIONS: Record<string, string> = {
  "/auth/sign-up": "Create your free OraOne account with a one-time email code. No password.",
  "/auth/sign-in": "Sign in to OraOne with a one-time email code. No password.",
  "/auth/forgot-password": "OraOne uses one-time email codes, so there is no password to reset.",
  "/auth/reset-password": "OraOne uses one-time email codes, so there is no password to reset.",
};

export function pageHead(title: string, routePath?: string) {
  const normalizedTitle = title.split(" · ")[0] || title;
  const path =
    routePath ||
    (title.startsWith("OraOne —")
      ? "/"
      : routeManifest.find((r) => r.title === normalizedTitle)?.path);
  const publicPage = path ? isIndexablePath(path) : false;
  const alignedTitle = (path ? TITLE_BY_PATH[path] : undefined) ?? title;
  // Private pages get a neutral, page-appropriate description and no
  // canonical or og:url: nothing about the signed-in area is described for
  // search or sharing, and the root head no longer supplies an og:url for
  // them to inherit. Sign-up must not describe itself as sign-in.
  const description = publicPage
    ? ((path ? PAGE_DESCRIPTIONS[path] : undefined) ??
      `${alignedTitle.split(" · ")[0]} with OraOne — a website AI chat assistant that answers from your own documents and captures leads.`)
    : ((path ? PRIVATE_PAGE_DESCRIPTIONS[path] : undefined) ?? "OraOne account area.");
  const pageTitle = alignedTitle.startsWith("OraOne —") ? alignedTitle : `${alignedTitle} · OraOne`;
  const url = publicPage && path && !path.includes("$") ? `${SITE_URL}${path}` : undefined;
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
    scripts:
      publicPage && path && path !== "/"
        ? [
            {
              type: "application/ld+json",
              children: JSON.stringify({
                "@context": "https://schema.org",
                "@type": "BreadcrumbList",
                // Reflect the real hierarchy: nested pages (docs, help,
                // products, solutions) carry their parent level too, and
                // crumb names stay short instead of repeating the full
                // search title.
                itemListElement: [
                  { "@type": "ListItem", position: 1, name: "OraOne", item: `${SITE_URL}/` },
                  ...(() => {
                    const parentPath = path.slice(0, path.lastIndexOf("/"));
                    const parentName = BREADCRUMB_PARENT_BY_PATH[parentPath];
                    return parentName
                      ? [
                          {
                            "@type": "ListItem",
                            position: 2,
                            name: parentName,
                            item: `${SITE_URL}${parentPath}`,
                          },
                        ]
                      : [];
                  })(),
                  {
                    "@type": "ListItem",
                    position: BREADCRUMB_PARENT_BY_PATH[path.slice(0, path.lastIndexOf("/"))]
                      ? 3
                      : 2,
                    name: alignedTitle.split(" — ")[0]?.split(" · ")[0],
                    item: url,
                  },
                ],
              }),
            },
          ]
        : [],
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
    name: "Acme Help Centre",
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
  {
    conversations: 1250,
    resolved: 900,
    qualifiedLeads: 38,
    leadsSentToCrm: 5,
    appointments: 11,
    appointmentsViaChat: 9,
  },
  {
    conversations: 1680,
    resolved: 1220,
    qualifiedLeads: 44,
    leadsSentToCrm: 7,
    appointments: 13,
    appointmentsViaChat: 11,
  },
  {
    conversations: 1390,
    resolved: 1090,
    qualifiedLeads: 40,
    leadsSentToCrm: 6,
    appointments: 12,
    appointmentsViaChat: 10,
  },
  {
    conversations: 1930,
    resolved: 1420,
    qualifiedLeads: 50,
    leadsSentToCrm: 8,
    appointments: 15,
    appointmentsViaChat: 12,
  },
  {
    conversations: 1740,
    resolved: 1360,
    qualifiedLeads: 46,
    leadsSentToCrm: 7,
    appointments: 14,
    appointmentsViaChat: 11,
  },
  {
    conversations: 2210,
    resolved: 1620,
    qualifiedLeads: 54,
    leadsSentToCrm: 7,
    appointments: 14,
    appointmentsViaChat: 12,
  },
  {
    conversations: 2286,
    resolved: 2178,
    qualifiedLeads: 54,
    leadsSentToCrm: 8,
    appointments: 15,
    appointmentsViaChat: 12,
  },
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

export const sampleMetrics = (() => {
  const conversations = sampleDailySeed.reduce((sum, row) => sum + row.conversations, 0);
  const answeredByAi = sampleDailySeed.reduce((sum, row) => sum + row.resolved, 0);
  const qualifiedLeads = sampleDailySeed.reduce((sum, row) => sum + row.qualifiedLeads, 0);
  const leadsSentToCrm = sampleDailySeed.reduce((sum, row) => sum + row.leadsSentToCrm, 0);
  const appointments = sampleDailySeed.reduce((sum, row) => sum + row.appointments, 0);
  const appointmentsViaChat = sampleDailySeed.reduce(
    (sum, row) => sum + row.appointmentsViaChat,
    0,
  );
  return {
    conversations,
    answeredByAi,
    answeredByAiPercent: (answeredByAi / conversations) * 100,
    qualifiedLeads,
    qualifiedLeadPercent: (qualifiedLeads / conversations) * 100,
    leadsSentToCrm,
    appointments,
    appointmentsViaChat,
    appointmentsViaChatPercent: (appointmentsViaChat / appointments) * 100,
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
