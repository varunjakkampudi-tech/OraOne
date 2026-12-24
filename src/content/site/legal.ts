import type { SitePage } from "./types";

// Published legal pages in plain language. Version 2026-12-21.
// Contact for legal, privacy and grievance matters: founder@oraone.in.

const UPDATED = "December 2026";

export const legalPages: SitePage[] = [
  {
    kind: "article",
    path: "/privacy",
    title: "Privacy notice | OraOne",
    eyebrow: "Legal",
    lead: "What information OraOne collects, why, and what you can do about it.",
    updated: UPDATED,
    sections: [
      {
        heading: "Information we collect",
        body: [],
        list: [
          "Account details: your email address and the name you enter.",
          "Business content: assistant instructions, uploaded documents and the conversations your assistants have.",
          "Visitor data from your website: the messages visitors send, the domain they used and details they choose to leave.",
          "Technical data: request logs and security events needed to run and protect the service.",
          "Messages and updates: details you send through contact forms, and the email address you confirm for OraOne updates (such as pricing launch news) until you unsubscribe.",
        ],
      },
      {
        heading: "How we use it",
        body: [
          "We use this information to run OraOne, answer your questions with your assistants, keep accounts secure and improve reliability. We do not sell personal information.",
        ],
      },
      {
        heading: "AI providers",
        body: [
          "To generate answers, the text of a conversation and the relevant parts of your documents are sent to OpenRouter, which passes them to the AI model provider chosen for your assistant.",
        ],
      },
      {
        heading: "Retention and deletion",
        body: [
          "We keep your account, business content and conversations while your account is active, so your assistants can use them. You can delete documents, assistants and conversations from the studio at any time.",
          "If you delete your account, your sign-in identity is removed, your sessions are revoked, and workspaces only you belonged to are deleted and become inaccessible. Signup-consent and audit records are retained without your name or email, so we can show what was accepted and keep the service secure.",
          "Sign-in codes expire after five minutes. Error and security records are deleted after 30 days. Backups are encrypted and rotated: the newest 14 daily backups and 5 pre-deploy backups are kept, and older backups are deleted, so deleted information leaves backups as they rotate.",
        ],
      },
      {
        heading: "Your choices",
        body: [
          "You can export or delete your account from the studio. You can also ask to see, correct or delete personal information we hold about you, or raise a privacy grievance, by emailing founder@oraone.in. We verify requests through your account email and respond within 30 days.",
        ],
      },
      {
        heading: "Cookies, hosting and transfers",
        body: [
          "OraOne uses essential session cookies and a small preference value; see the Cookie notice. Email codes and transactional email are sent through Resend. AI answers are generated through OpenRouter and the model provider selected for an assistant, which may process conversation text outside India. We share personal information only with providers needed to run the service, or where the law requires it.",
        ],
      },
      {
        heading: "Contact",
        body: ["Questions about this page: email founder@oraone.in."],
      },
    ],
  },
  {
    kind: "article",
    path: "/terms",
    title: "Terms of service | OraOne",
    eyebrow: "Legal",
    lead: "The rules for using OraOne.",
    updated: UPDATED,
    sections: [
      {
        heading: "Using OraOne",
        body: [
          "You must be at least 18 years old and authorised to act for the business you create. You are responsible for the content you upload and for what your assistants say on your behalf. OraOne support and legal contact: founder@oraone.in.",
        ],
      },
      {
        heading: "Availability",
        body: [
          "AI Chat is in free beta. Features are labelled by status, and features that are not labelled as available may change or not be released.",
        ],
      },
      {
        heading: "Your content",
        body: [
          "You keep ownership of your content. You give us permission to process it to provide the service.",
        ],
      },
      {
        heading: "Acceptable use",
        body: ["Follow the acceptable use rules. We may suspend access that breaks them."],
      },
      {
        heading: "Liability and changes",
        body: [
          "OraOne is provided during free beta on an as-is and as-available basis, without warranties. To the extent permitted by law, OraOne is not liable for indirect or consequential loss, and total liability is limited to the amount you paid for OraOne in the previous 12 months. These terms are governed by the laws of India. We will announce material changes in advance by email or in the product.",
        ],
      },
      {
        heading: "Contact",
        body: ["Questions about this page: email founder@oraone.in."],
      },
    ],
  },
  {
    kind: "article",
    path: "/cookies",
    title: "Cookie notice | OraOne",
    eyebrow: "Legal",
    lead: "The cookies OraOne uses and why.",
    updated: UPDATED,
    sections: [
      {
        heading: "Essential cookies",
        body: [
          "Session cookies keep you signed in. They are httpOnly, so scripts cannot read them, and they are sent only over HTTPS in production. We cannot run the service without them.",
        ],
      },
      {
        heading: "Preferences",
        body: [
          "A small preference value remembers choices such as the sidebar state. It contains no personal information.",
        ],
      },
      {
        heading: "Analytics",
        body: ["OraOne does not set advertising or third-party tracking cookies on this site."],
      },
      {
        heading: "Contact",
        body: ["Questions about this page: email founder@oraone.in."],
      },
    ],
  },
  {
    kind: "article",
    path: "/acceptable-use",
    title: "Acceptable use | OraOne",
    eyebrow: "Legal",
    lead: "What you may and may not do with OraOne.",
    updated: UPDATED,
    sections: [
      {
        heading: "Scope",
        body: [
          "These rules apply to everyone who uses OraOne, including assistants built with it and the conversations they hold.",
        ],
      },
      {
        heading: "You may not",
        body: [],
        list: [
          "Use OraOne to send spam, scams or unlawful content",
          "Upload content you do not have the right to use",
          "Try to access another organization's data or bypass rate limits",
          "Use an assistant to pose as a person or impersonate another business",
        ],
      },
      {
        heading: "Enforcement",
        body: [
          "We may remove content, pause assistants or suspend accounts that break these rules.",
        ],
      },
      {
        heading: "Contact",
        body: ["Questions about this page: email founder@oraone.in."],
      },
    ],
  },
  {
    kind: "article",
    path: "/refund-policy",
    title: "Refund policy | OraOne",
    eyebrow: "Legal",
    lead: "How refunds will work once paid plans are available. Nothing is charged today.",
    updated: UPDATED,
    sections: [
      {
        heading: "Current position",
        body: ["No payment details are collected and no charges are made during the free beta."],
      },
      {
        heading: "Before paid plans",
        body: [
          "Before any paid plan starts, we will publish its refund terms and tell account owners in advance.",
        ],
      },
      {
        heading: "Contact",
        body: ["Questions about this page: email founder@oraone.in."],
      },
    ],
  },
];
