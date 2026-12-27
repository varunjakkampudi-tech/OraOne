import { PRIMARY_CTA } from "@/components/site/layout";
import type { SitePage } from "./types";

const SIGNUP = PRIMARY_CTA;

// Pricing, roadmap and company pages, in site order. Assembled in marketing.ts.
export const marketingCompanyPages: SitePage[] = [
  {
    kind: "pricing",
    path: "/pricing",
    title: "Pricing | OraOne",
    eyebrow: "Pricing",
    lead: "OraOne is in free beta. Paid plans are not available yet, there is no paid checkout, and no payment details are collected. Sign up free with an email code.",
    plans: [
      {
        name: "Free beta",
        price: "Free",
        summary:
          "Sign up free while the website chat assistant is in beta. Everything available today is included at no charge.",
        items: [
          "Assistants and knowledge uploads",
          "Website widget and browser SDK",
          "Team inbox, leads and analytics",
          "REST API keys and webhooks",
        ],
        cta: SIGNUP,
      },
    ],
    notes: [
      "Paid plans are not yet available. There is nothing to buy and no checkout on this page.",
      "No payment details are collected during the beta, and nothing is charged.",
      "Paid plans and usage limits will be published before any charge starts, with notice to account owners.",
      "Questions before you sign up? Use the contact page, or email founder@oraone.in directly.",
    ],
    faqs: [
      {
        q: "Are paid plans available?",
        a: "No. Paid plans are not yet available and pricing is not final. The free beta is the only way to use OraOne today — sign up free with an email code.",
      },
      {
        q: "How do I get access?",
        a: "Sign up free with your email address. Questions first? Email founder@oraone.in.",
      },
      {
        q: "Will I be charged later?",
        a: "Not without notice. Any paid plan will be announced in advance and you can decide then.",
      },
      {
        q: "Can I keep my data if plans change?",
        a: "Yes. Your conversations and documents stay in your account.",
      },
    ],
  },
  {
    kind: "list",
    path: "/roadmap",
    title: "Roadmap | OraOne",
    eyebrow: "Roadmap",
    lead: "What is in development, what is planned and what is a long-term vision. No dates are promised.",
    items: [
      {
        id: "r1",
        title: "AI Chat",
        text: "Website assistants, knowledge, inbox, leads, API and webhooks.",
        status: "active",
      },
      {
        id: "r2",
        title: "Staff replies on more channels",
        text: "Inbox replies already work for website chat. Delivering them on WhatsApp, Instagram and email needs each channel set up and tested.",
        status: "in-development",
      },
      {
        id: "r3",
        title: "Voice calls",
        text: "Assistants that answer phone calls. Needs telephony setup and testing.",
        status: "planned",
      },
      {
        id: "r4",
        title: "WhatsApp",
        text: "The website assistant on WhatsApp. Needs Meta business setup and approval.",
        status: "planned",
      },
      {
        id: "r12",
        title: "Telugu language support",
        text: "Chat in Telugu, tested against real business documents before release.",
        status: "planned",
      },
      {
        id: "r5",
        title: "Omnichannel Communication Hub",
        text: "One inbox for every channel.",
        status: "planned",
      },
      {
        id: "r6",
        title: "Workflow Automation Platform",
        text: "Triggers and actions for follow-ups.",
        status: "planned",
      },
      {
        id: "r7",
        title: "AI Studio & Agent Builder",
        text: "Build and configure your own agents.",
        status: "planned",
      },
      {
        id: "r8",
        title: "Marketplace",
        text: "Agents, templates and connectors.",
        status: "planned",
      },
      {
        id: "r9",
        title: "Mobile Applications",
        text: "Run the business from a phone.",
        status: "planned",
      },
      {
        id: "r10",
        title: "Enterprise Edition",
        text: "Governance and deployment for larger organisations.",
        status: "planned",
      },
      {
        id: "r11",
        title: "OraOne OS",
        text: "A long-term operating layer for AI and business communication.",
        status: "vision",
      },
    ],
  },
  {
    kind: "article",
    path: "/status",
    title: "Status | OraOne",
    eyebrow: "Status",
    lead: "Current status for OraOne AI Chat.",
    updated: "December 2026",
    sections: [
      {
        heading: "Beta status: AI Chat",
        body: [
          "The website chat assistant is in free beta. The sample workspace uses example data. Uptime history is not published yet, so no availability figures are shown here.",
        ],
      },
      {
        heading: "Public incident history",
        body: [
          "A public incident log is not available yet. No uptime or incident data is published on this page.",
        ],
      },
    ],
  },
  {
    kind: "article",
    path: "/security",
    title: "Security | OraOne",
    eyebrow: "Security",
    lead: "How OraOne protects accounts and business information today.",
    updated: "December 2026",
    sections: [
      {
        heading: "Sign-in",
        body: [
          "Sign-in uses one-time email codes, not passwords. Codes expire after five minutes and work once.",
          "Sessions use short-lived tokens in httpOnly cookies that scripts cannot read.",
        ],
      },
      {
        heading: "Separation of business data",
        body: [
          "Each organization and workspace is separated on the server, and the database enforces that separation with row-level security. Every request is checked against the member's role.",
        ],
      },
      {
        heading: "Protection against abuse",
        body: [
          "Sign-in and API endpoints are rate-limited. The website chat checks each visitor's domain and request rate.",
        ],
      },
      {
        heading: "Certifications",
        body: [
          "OraOne does not hold formal certifications yet. Certifications and test results will be published here when they exist.",
        ],
      },
    ],
  },
  {
    kind: "article",
    path: "/about",
    title: "About | OraOne",
    eyebrow: "About",
    lead: "OraOne is a website AI chat assistant that answers from your business documents, with lead capture and a team inbox. That is the current product — everything else is roadmap.",
    updated: "December 2026",
    pullquote:
      "Knowledge, conversations and leads, designed to stay connected so that answers and handoffs make sense.",
    sections: [
      {
        heading: "Why we are building it",
        body: [
          "Customers ask the same questions at any hour, and good enquiries are lost when nobody is free to reply. The assistant is designed to answer from your documents, then hand unanswered or complex enquiries to your team with their details.",
        ],
      },
      {
        heading: "How we approach it",
        body: [
          "Each capability is labelled with its status — available in free beta, coming soon, or longer term. Knowledge, conversations and leads are designed to stay connected, whatever the channel.",
        ],
      },
      {
        heading: "Where we are",
        body: [
          "The website chat assistant is in free beta: document uploads, cited answers, lead capture, the team inbox and staff replies to website-chat visitors — sign up free with an email code.",
          "WhatsApp and voice calls are on the roadmap. Telugu is coming soon and still needs testing with real business documents before release; we promise no dates.",
        ],
      },
      {
        heading: "Talk to us",
        body: ["Questions, pricing or support: email founder@oraone.in."],
      },
    ],
  },
  {
    kind: "article",
    path: "/changelog",
    title: "Changelog | OraOne",
    eyebrow: "Changelog",
    lead: "What has changed in OraOne.",
    updated: "December 2026",
    sections: [
      {
        heading: "Free beta",
        body: [
          "OraOne website chat is live in free beta: document uploads with cited answers, lead capture, the team inbox, analytics, REST API and webhooks. WhatsApp, voice calls and Telugu are coming soon. Product updates will be listed here as they ship.",
        ],
      },
    ],
  },
  {
    kind: "form",
    path: "/contact",
    title: "Contact | OraOne",
    eyebrow: "Contact",
    lead: "Ask about pricing or anything else. Send this form, or email founder@oraone.in directly. To start using OraOne, sign up free — no request needed.",
    fields: ["name", "email", "company", "message"],
    messageLabel: "Your message",
    submitLabel: "Send message",
    notice:
      "This form sends your message to OraOne and we reply to the email address you give. Prefer your own mail app? Email founder@oraone.in directly.",
    submitType: "contact",
  },
  {
    kind: "form",
    path: "/demo",
    title: "Sample demo | OraOne",
    eyebrow: "Sample demo",
    lead: "See how the assistant, inbox and leads fit together. Everything on this page and in the sample workspace is example data — not real customers or results.",
    fields: ["name", "email", "company", "message"],
    messageLabel: "What would you like to see with your own documents?",
    submitLabel: "Request a walkthrough",
    notice:
      "Want a walkthrough with your own documents in mind? Send this form and we reply to the email address you give. You can also email founder@oraone.in directly.",
    submitType: "demo",
    sample: true,
  },
];
