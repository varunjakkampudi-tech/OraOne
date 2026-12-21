import { PRIMARY_CTA, SECONDARY_CTA } from "@/components/site/layout";
import { USE_CASES } from "./home";
import type { SitePage } from "./types";

const SAMPLE = SECONDARY_CTA;
const SIGNUP = PRIMARY_CTA;

// Solution pages, in site order. Assembled in marketing.ts.
export const marketingSolutionPages: SitePage[] = [
  {
    kind: "hub",
    path: "/solutions",
    title: "Solutions | OraOne",
    eyebrow: "Solutions",
    lead: "How businesses use an assistant day to day.",
    cards: [
      {
        title: "Customer support",
        text: "Answer common questions and pass on the rest.",
        to: "/solutions/customer-support",
      },
      {
        title: "Lead generation",
        text: "Capture enquiries while visitors are still on the page.",
        to: "/solutions/lead-generation",
      },
      {
        title: "Sales",
        text: "Answer product questions from your own material.",
        to: "/solutions/sales",
      },
      {
        title: "Small business",
        text: "A simple front desk that is open outside hours.",
        to: "/solutions/small-business",
      },
    ],
  },
  {
    kind: "product",
    path: "/solutions/customer-support",
    title: "Customer support | OraOne",
    eyebrow: "Solution",
    hero: {
      title: "Answer common questions before they become tickets",
      lead: "Your assistant answers from your help content and gives your team the conversations that need a person.",
      primary: SIGNUP,
      secondary: SAMPLE,
    },
    problem:
      "Support teams spend much of the day on questions that are already answered in a document.",
    outcomes: [
      "Common questions answered from your help content",
      "Full history for the team",
      "Hard cases passed to a person",
    ],
    capabilities: [
      {
        title: "Answers from help content",
        text: "Upload guides, FAQs and policies.",
        status: "available",
      },
      { title: "Shared inbox", text: "Read every chat and its history.", status: "available" },
      {
        title: "Handover to a person",
        text: "Mark a conversation for your team.",
        status: "available",
      },
    ],
    useCases: USE_CASES.slice(3, 4),
    steps: [
      { title: "Upload help content", text: "Guides, FAQs, returns and opening hours." },
      { title: "Test common questions", text: "Ask what customers ask and check the answers." },
      { title: "Publish", text: "Add the chat where customers look for help." },
    ],
    faqs: [
      {
        q: "What happens to a question the assistant cannot answer?",
        a: "It says so, and the conversation is marked for your team.",
      },
    ],
    cta: {
      title: "Try it with your own help content",
      text: "Request access during the beta, or view the sample demo first.",
      primary: SIGNUP,
    },
  },
  {
    kind: "product",
    path: "/solutions/lead-generation",
    title: "Lead generation | OraOne",
    eyebrow: "Solution",
    hero: {
      title: "Turn website visitors into leads",
      lead: "The assistant asks the right questions, records the details and scores each lead for your team.",
      primary: SIGNUP,
      secondary: SAMPLE,
    },
    problem: "Visitors leave without a trace, or an enquiry waits a day for a reply.",
    outcomes: [
      "Enquiries captured while visitors are on the page",
      "Each lead scored and tracked",
      "A clear list of who needs a reply",
    ],
    capabilities: [
      {
        title: "Lead capture in the chat",
        text: "Name, email and the reason for the enquiry.",
        status: "available",
      },
      {
        title: "Lead status and score",
        text: "Track new, qualified and won leads.",
        status: "available",
      },
      { title: "Lead webhooks", text: "Send new leads to your CRM.", status: "available" },
    ],
    useCases: USE_CASES.slice(1, 2),
    steps: [
      { title: "Choose what to ask", text: "Decide the details the assistant collects." },
      { title: "Publish the widget", text: "Place it where enquiries come from." },
      { title: "Work the list", text: "Follow up qualified leads each day." },
    ],
    faqs: [
      {
        q: "Can leads go to my CRM?",
        a: "Yes — OraOne can automatically send each new lead to your CRM or another system your developer connects.",
      },
    ],
    cta: {
      title: "Start capturing leads",
      text: "Request access during the beta, or view the sample demo first.",
      primary: SIGNUP,
    },
  },
  {
    kind: "product",
    path: "/solutions/sales",
    title: "Sales | OraOne",
    eyebrow: "Solution",
    hero: {
      title: "Qualify enquiries before your team calls",
      lead: "The assistant answers product questions from your material and records what each prospect needs.",
      primary: SIGNUP,
      secondary: SAMPLE,
    },
    problem:
      "Sales teams lose time on enquiries that are not a fit, and can miss the ones that are.",
    outcomes: [
      "Product questions answered from your material",
      "Prospects described by their need",
      "Your team talks to the right people first",
    ],
    capabilities: [
      {
        title: "Product answers",
        text: "Upload brochures, price lists and FAQs.",
        status: "available",
      },
      {
        title: "Qualification notes",
        text: "Each lead records the details from the chat.",
        status: "available",
      },
      { title: "Meeting booking", text: "Book a call from the conversation.", status: "planned" },
    ],
    useCases: USE_CASES.slice(4, 5),
    steps: [
      { title: "Upload sales material", text: "Brochures, price lists and case summaries." },
      { title: "Set qualifying questions", text: "Decide what a good enquiry looks like." },
      { title: "Work qualified leads", text: "Start with leads marked qualified." },
    ],
    faqs: [
      {
        q: "Does the assistant quote prices?",
        a: "Only prices that are in the documents you upload.",
      },
    ],
    cta: {
      title: "Explore with your own material",
      text: "Request access during the beta, or view the sample demo first.",
      primary: SIGNUP,
    },
  },
  {
    kind: "product",
    path: "/solutions/small-business",
    title: "Small business | OraOne",
    eyebrow: "Solution",
    hero: {
      title: "A front desk that is open outside hours",
      lead: "Set it up with your own information — most owners finish the basics in one sitting — and keep answering customers while you work.",
      primary: SIGNUP,
      secondary: SAMPLE,
    },
    problem:
      "A small team cannot be online all day, and every missed message can be a lost customer.",
    outcomes: [
      "Customers answered outside working hours",
      "No coding skills needed — paste one line of code, or ask whoever manages your website",
      "Your information stays in your control",
    ],
    capabilities: [
      { title: "Simple setup", text: "Add documents and publish the widget.", status: "available" },
      { title: "Team access", text: "Invite the people who read the inbox.", status: "available" },
      {
        title: "Usage overview",
        text: "Conversations and leads in analytics.",
        status: "available",
      },
    ],
    useCases: USE_CASES.slice(2, 3),
    steps: [
      {
        title: "Describe your business",
        text: "Hours, services and how you like to be contacted.",
      },
      { title: "Add your information", text: "Price lists, menus or service details." },
      { title: "Publish", text: "Allow your domain and add the chat to your site." },
    ],
    faqs: [
      {
        q: "Do I need technical skills?",
        a: "No. A developer can help, but setup is designed for business owners.",
      },
    ],
    cta: {
      title: "Set up your front desk",
      text: "Request access during the beta, or view the sample demo first.",
      primary: SIGNUP,
    },
  },
];
