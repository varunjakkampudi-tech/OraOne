export const COMPARE_ROWS = [
  {
    group: "OraOne",
    bestFor: "Indian small businesses and startups that want a simple AI front desk",
    channels: "Website chat today; WhatsApp and voice on the roadmap",
    pricing: "Free beta; no payment details and no paid plan announced",
    choose:
      "Choose OraOne for cited answers from your documents, lead capture and one team inbox without a complex helpdesk setup.",
  },
  {
    group: "Intercom Fin, Zendesk AI, Freshdesk Freddy",
    bestFor: "Established support teams that need a full helpdesk, routing, SLAs and agent tools",
    channels: "Chat, email, voice and social, depending on plan",
    pricing: "Seats plus AI outcomes, resolutions or sessions",
    choose:
      "Choose these when you already run a large support operation. OraOne is deliberately narrower and simpler today.",
  },
  {
    group: "Crisp, Tidio Lyro, HubSpot",
    bestFor: "Small teams that want live chat, a shared inbox and AI in one familiar tool",
    channels: "Website chat first, with messaging and CRM options by plan",
    pricing: "Workspace, conversation or seat-based plans",
    choose:
      "Choose these for mature live-chat and CRM workflows. Choose OraOne when document-grounded answers and enquiry capture are the main job.",
  },
  {
    group: "Chatbase, Botpress, Voiceflow",
    bestFor: "Builders who want to design custom agents, flows, tools and integrations",
    channels: "Website and messaging deployments, depending on build",
    pricing: "Message credits, conversations or usage-based plans",
    choose:
      "Choose these for maximum build flexibility. Choose OraOne when you want the business workflow ready without designing an agent from scratch.",
  },
  {
    group: "Wati, AiSensy, Interakt, Gallabox, Gupshup",
    bestFor: "Indian businesses whose customer conversations already happen on WhatsApp",
    channels: "WhatsApp first; Instagram and campaigns on selected plans",
    pricing: "Monthly platform plans plus Meta message charges; AI may be an add-on",
    choose:
      "Choose these if WhatsApp is required today. OraOne does not claim WhatsApp as live yet; it is on the roadmap.",
  },
  {
    group: "Retell, Vapi, Bland, Sarvam voice",
    bestFor: "Teams with developers who want to build and run their own AI phone agent",
    channels: "Voice calls; chat and messaging depend on what you build around them",
    pricing: "Per-minute usage, often plus model, voice and phone charges",
    choose:
      "Choose these for full control of the call stack today. OraOne voice is on the roadmap, so it is not presented as a live calling product.",
  },
  {
    group: "Yellow.ai, Haptik, Verloop",
    bestFor: "Mid-market and enterprise teams needing multilingual chat and voice at scale",
    channels: "WhatsApp, web, voice, social and contact-centre channels",
    pricing: "Mostly custom or enterprise pricing",
    choose:
      "Choose these for large, assisted implementations. Choose OraOne for a focused website front desk you can test in free beta.",
  },
] as const;

export const COMPARE_FAQS = [
  {
    q: "What is the best AI chat tool for an Indian small business?",
    a: "It depends on the main channel. If customers mainly use WhatsApp today, a WhatsApp-first platform is the honest fit. If enquiries start on your website and answers live in your documents, OraOne is built for that job: cited answers, lead capture and a team inbox.",
  },
  {
    q: "Does OraOne replace Intercom, Zendesk or Freshdesk?",
    a: "Not for a large helpdesk today. Those products offer deeper ticketing, routing and workforce tools. OraOne focuses on a simpler front desk for website enquiries, with human handover when a person is needed.",
  },
  {
    q: "Can I move my knowledge from another chatbot to OraOne?",
    a: "Yes. Export or collect your FAQs, help articles, price lists and policy documents, add them to OraOne, test the answers against real customer questions, then replace the website widget when the answers are ready.",
  },
  {
    q: "Will I be charged for every AI answer?",
    a: "Not in the free beta. OraOne asks for no payment details today and has announced no paid plan, so there is no per-answer, per-resolution or per-message bill to surprise you. Check the pricing page for the current position before you rely on it.",
  },
  {
    q: "Is WhatsApp available in OraOne today?",
    a: "No. Website chat is the live product in free beta. WhatsApp and voice calls are on the roadmap and are not presented as live features.",
  },
] as const;

export const SWITCHING_CHECKLIST = [
  "Export FAQs, help articles, price lists and policies from your current tool.",
  "Remove outdated prices, offers and answers before adding documents to OraOne.",
  "Test with the 20 questions customers ask most, including questions OraOne should not answer.",
  "Check that every answer cites the right source and that complex enquiries reach your team.",
  "Add the OraOne widget, keep the old tool available while you test in free beta, then switch fully when ready.",
] as const;
