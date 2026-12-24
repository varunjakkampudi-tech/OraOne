import { PRIMARY_CTA, SECONDARY_CTA } from "@/components/site/layout";
import type { LandingPage, UseCase } from "./types";

// Home page content in its own module: the home route imports this directly
// instead of sitePage("/") from the content index, so the home bundle does
// not carry every marketing/docs/legal page. marketing.ts re-includes it in
// marketingPages so SITE_PAGES, sitemap and tests still see the full set.
// Copy rules are unchanged: plain language, honest status on every
// capability, use cases are illustrative examples, not customers or results.

export const USE_CASES: UseCase[] = [
  {
    industry: "Dental clinic",
    problem: "Patients message at night about hours and treatments.",
    assistant:
      "answers from the clinic's own FAQ, then collects a name, phone number and preferred time.",
    team: "gets a request to confirm the next morning. The assistant never confirms appointments.",
  },
  {
    industry: "Plumbing services",
    problem: "Customers ask about service areas and visit charges while you are on a job.",
    assistant:
      "explains the areas and charges you have published, then takes the address and a job summary.",
    team: "gets a lead with the job details, ready to assign.",
  },
  {
    industry: "Fitness studio",
    problem: "The same questions about batches, trials and memberships, all day.",
    assistant: "answers from your timetable and price list, and offers a trial booking request.",
    team: "gets interested members in one inbox, and fewer repeat questions at the front desk.",
  },
  {
    industry: "Online shop",
    problem: "Shoppers ask about delivery times, returns and sizing.",
    assistant: "answers from your policy pages and passes order-specific problems to a person.",
    team: "gets a short list of questions that need a human, and sees which questions come up most.",
  },
  {
    industry: "CA or law practice",
    problem: "Prospects want to know if you can take on their matter.",
    assistant:
      "describes your practice areas and what to prepare. It gives no legal or tax advice.",
    team: "gets a structured intake summary to review.",
  },
  {
    industry: "Real estate agency",
    problem: "Buyers and tenants ask about listings, site visits and documents.",
    assistant: "answers from your listing details and takes site-visit requests.",
    team: "gets visit requests in the inbox, and a record of common questions for your listings.",
  },
];

const SAMPLE = SECONDARY_CTA;
const SIGNUP = PRIMARY_CTA;

export const homePage: LandingPage = {
  kind: "landing",
  path: "/",
  title: "OraOne — AI front desk for Indian small businesses.",
  eyebrow: "AI front desk for Indian businesses · Free beta",
  hero: {
    title: "An AI front desk for your website",
    lead: "It answers customer questions from your own documents and captures leads for your team — including after hours, when nobody is at the desk.",
    primary: SIGNUP,
    secondary: SAMPLE,
    note: "Free beta — no payment details. Passwordless email-code sign-up.",
  },
  statusLine: [],
  outcomes: [],
  steps: [
    {
      title: "Add your documents",
      text: "Upload the documents your answers already live in — price lists, FAQs, policies, service details — as PDF, Word, Excel, PowerPoint, CSV, JSON, HTML, Markdown or text files.",
    },
    {
      title: "Test the answers",
      text: "Ask the questions your customers actually ask in the playground. Check the cited source, then adjust the instructions.",
    },
    {
      title: "Add the chat to your site",
      text: "Allow your domain, paste one line of code and publish. Leads and conversations land in your inbox.",
    },
  ],
  capabilities: [
    {
      title: "Website chat",
      text: "A chat bubble for your site with a welcome message and suggested questions, added with one line of code.",
      status: "available",
    },
    {
      title: "Answers from your documents",
      text: "Replies are grounded in the files you upload and cite the document they came from. No source, no made-up answer.",
      status: "available",
    },
    {
      title: "Team inbox and leads",
      text: "Every conversation and captured enquiry in one inbox, with history, lead status and score.",
      status: "available",
    },
    {
      title: "Staff replies from the inbox",
      text: "Write back to a website-chat visitor from inside OraOne; they read it in the chat thread. Replies on WhatsApp, Instagram or email need that channel set up first.",
      status: "available",
    },
    {
      title: "WhatsApp",
      text: "The same assistant on WhatsApp. Needs Meta business setup and approval before it can go live.",
      status: "planned",
    },
    {
      title: "Telugu and voice",
      text: "Telugu-language chat and assistants that answer phone calls. Both need setup and testing before release.",
      status: "planned",
    },
  ],
  useCases: USE_CASES.slice(0, 6),
  faqs: [
    {
      q: "Who is OraOne for?",
      a: "Indian small businesses and startups that get repeat enquiries — clinics, salons, coaching institutes, local services, shops and practices. Today the front desk works as website chat; WhatsApp and voice are on the roadmap.",
    },
    {
      q: "What is built so far?",
      a: "The website chat assistant: document uploads, cited answers, lead capture, team inbox, analytics, REST API and webhooks. It is in free beta — sign up free with an email code, and expect rough edges.",
    },
    {
      q: "Where do the answers come from?",
      a: "From the documents you upload. Each reply cites its source, and if your documents do not cover a question, the assistant says so instead of guessing.",
    },
    {
      q: "Do I need a developer?",
      a: "No. Paste one line of code into your site. A developer can use the browser SDK, React component or REST API instead.",
    },
    {
      q: "How much does it cost?",
      a: "Nothing during the beta, and no payment details are collected. Paid pricing will be announced in advance — see the pricing page.",
    },
    {
      q: "Does it work on WhatsApp, in Telugu, or by phone?",
      a: "Not for public release yet. WhatsApp and voice calls are on the roadmap. Telugu and other Indian languages are coming soon and still need testing with real business documents before release.",
    },
    {
      q: "Can my team reply from the inbox?",
      a: "Yes, for website chat: your team replies in the inbox and the visitor reads it in the chat thread. Replying on WhatsApp, Instagram or email needs that channel set up first.",
    },
    {
      q: "What is included in the free beta?",
      a: "Everything built so far: website chat, document uploads with cited answers, lead capture, team inbox, analytics, REST API and webhooks. WhatsApp, voice calls and Telugu are not included yet — they are planned and will be labelled Coming soon until they are tested and released.",
    },
    {
      q: "What happens when the assistant does not know?",
      a: "It says so instead of guessing, and the question still lands in your inbox so a person can follow up. Adding the missing answer to your documents fixes it for the next visitor.",
    },
    {
      q: "What happens to my documents and customer data?",
      a: "Your documents and conversations stay in your workspace while your account is active, and personal information is not sold. To generate an answer, the conversation text and the relevant parts of your documents are sent to the AI model provider for your assistant. You can delete documents, assistants and conversations, or export and delete your account, from the studio — the privacy notice has the full detail.",
    },
    {
      q: "Can I pause or remove the chat from my site?",
      a: "Yes. The chat is added with one line of code, so removing that line takes it off your site. Your documents, conversations and leads stay in OraOne until you delete them.",
    },
  ],
  showcase: true,
  cta: {
    title: "Put an AI front desk on your website",
    text: "Sign up free to add your documents and test the answers before you publish. Prefer to look first? The sample demo shows the inbox and leads with example data.",
    primary: SIGNUP,
  },
};
