import { PRIMARY_CTA, SECONDARY_CTA } from "@/components/site/layout";
import { USE_CASES } from "./home";
import type { SitePage } from "./types";

const SAMPLE = SECONDARY_CTA;
const SIGNUP = PRIMARY_CTA;

// Product, feature and platform pages, in site order. Assembled in marketing.ts.
export const marketingProductPages: SitePage[] = [
  {
    kind: "hub",
    path: "/products",
    title: "Capabilities | OraOne",
    eyebrow: "Platform",
    lead: "One product is built so far: the website AI chat assistant, in free beta — sign up free with an email code. Everything else is labelled with its real status.",
    cards: [],
  },
  {
    kind: "product",
    path: "/products/ai-chat",
    title: "AI Chat | OraOne",
    eyebrow: "AI Chat · Free beta",
    hero: {
      title: "AI Chat for your website",
      lead: "An assistant that answers from your documents, shares the conversation with your team and captures leads.",
      primary: SIGNUP,
      secondary: SAMPLE,
    },
    problem:
      "Customers ask the same questions again and again. Enquiries arrive when nobody is free, and good leads go cold.",
    outcomes: [
      "Visitors get an answer straight away",
      "Each enquiry is saved with its conversation",
      "Your team sees who needs a reply",
    ],
    capabilities: [
      {
        title: "Assistants",
        text: "Write instructions and test answers in the playground.",
        status: "available",
      },
      {
        title: "Knowledge",
        text: "Upload documents. Replies cite their source.",
        status: "available",
      },
      {
        title: "Website widget",
        text: "Script tag, browser SDK or React component.",
        status: "available",
      },
      {
        title: "Team inbox and leads",
        text: "Read history and track each lead's status.",
        status: "available",
      },
      {
        title: "REST API and webhooks",
        text: "Send chat from your systems and receive events.",
        status: "available",
      },
      {
        title: "Staff replies",
        text: "Reply to a website-chat visitor from the inbox. Other channels need setup first.",
        status: "available",
      },
    ],
    useCases: USE_CASES.slice(0, 3),
    steps: [
      { title: "Create an assistant", text: "Name it and write its first instructions." },
      {
        title: "Add knowledge",
        text: "Upload the files your customers' questions are answered from.",
      },
      { title: "Add it to your site", text: "Allow your domain, copy the code and publish." },
    ],
    faqs: [
      {
        q: "Which AI models are used?",
        a: "Models are hosted through OpenRouter. Your plan decides which models are available.",
      },
      {
        q: "Can I see what the assistant said?",
        a: "Yes. Every conversation is in the inbox, with the sources used for each answer.",
      },
    ],
    showcase: true,
    cta: {
      title: "Try it with your own documents",
      text: "Sign up free during the beta, or look at the sample demo first — it uses example data only.",
      primary: SIGNUP,
    },
  },
  {
    kind: "list",
    path: "/features",
    title: "Features | OraOne",
    eyebrow: "Features",
    lead: "What the website chat assistant does today, what is still being built, and what is only on the roadmap. Every feature carries its real status.",
    items: [
      {
        id: "f1",
        title: "Website chat widget",
        text: "Bubble, welcome message and suggested questions.",
        status: "available",
      },
      {
        id: "f2",
        title: "Knowledge uploads",
        text: "PDF, Word (DOCX), Excel (XLSX/XLSM), PowerPoint (PPTX), CSV, JSON, HTML/HTM, Markdown (MD) and text (TXT) files.",
        status: "available",
      },
      {
        id: "f3",
        title: "Playground",
        text: "Test an assistant before it goes live.",
        status: "available",
      },
      {
        id: "f4",
        title: "Team inbox",
        text: "Conversation history and status.",
        status: "available",
      },
      {
        id: "f5",
        title: "Leads",
        text: "Enquiries from the chat, with status and score.",
        status: "available",
      },
      {
        id: "f6",
        title: "Analytics",
        text: "Conversations by status and top assistants.",
        status: "available",
      },
      {
        id: "f7",
        title: "Team invitations",
        text: "Invite colleagues and manage their access.",
        status: "available",
      },
      {
        id: "f8",
        title: "REST API and webhooks",
        text: "Scoped API keys and event delivery.",
        status: "available",
      },
      {
        id: "f9",
        title: "Staff replies",
        text: "Reply to a website-chat visitor from the inbox. Other channels need setup first.",
        status: "available",
      },
      {
        id: "f10",
        title: "Phone calls",
        text: "Answer calls with an AI assistant.",
        status: "planned",
      },
      {
        id: "f11",
        title: "WhatsApp",
        text: "The same assistant on WhatsApp. Needs Meta business setup and approval first.",
        status: "planned",
      },
      {
        id: "f13",
        title: "Telugu language support",
        text: "Chat in Telugu, tested with real business documents before release.",
        status: "planned",
      },
      {
        id: "f12",
        title: "Meeting booking",
        text: "Book a meeting from a conversation.",
        status: "planned",
      },
    ],
  },
  {
    kind: "article",
    path: "/platform",
    title: "Platform | OraOne",
    eyebrow: "Platform",
    lead: "How the pieces fit: an assistant answers first from your documents, and your team takes over when needed. The website chat is in free beta; other channels are planned.",
    updated: "December 2026",
    sections: [
      {
        heading: "One inbox",
        body: [
          "Every conversation is recorded with its history, the details collected and the assistant that handled it.",
        ],
      },
      {
        heading: "Assistant first, people when needed",
        body: [
          "The assistant answers from your documents and says when it does not know. Conversations can be handed to your team.",
        ],
      },
      {
        heading: "Connected to your tools",
        body: [
          "The widget, browser SDK, REST API and webhooks connect OraOne to the systems you already use.",
        ],
      },
    ],
  },
  {
    kind: "article",
    path: "/integrations",
    title: "Integrations | OraOne",
    eyebrow: "Integrations",
    lead: "What connects today and what is only planned. Nothing here is a live integration unless it is labelled as available.",
    updated: "December 2026",
    sections: [
      {
        heading: "Available",
        body: [],
        list: [
          "Website: script tag, browser SDK and React component",
          "REST API with scoped keys",
          "Webhooks for conversation, lead and document events",
        ],
      },
      {
        heading: "Planned — not live yet",
        body: [
          "These need third-party setup and approval before they can be offered, so no dates are promised.",
        ],
        list: ["WhatsApp (needs Meta business setup)", "Phone calls", "Email", "Calendar booking"],
      },
    ],
  },
];
