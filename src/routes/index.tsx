import { createFileRoute, Link } from "@tanstack/react-router";
import {
  ArrowRight,
  BookOpen,
  Bot,
  Check,
  FileText,
  Globe,
  Inbox,
  Languages,
  LayoutGrid,
  MessageSquare,
  PhoneCall,
  Plus,
  Search,
  Settings,
  Sparkles,
  Users,
  type LucideIcon,
} from "lucide-react";
import { SiteLayout } from "@/components/site/SiteLayout";
import { IconTile } from "@/components/site/IconTile";
import { BUSINESS_PHOTOS } from "@/components/site/images";
import { Button } from "@/components/ui/button";
import { homePage } from "@/content/site/home";
import { STATUS_LABEL } from "@/content/site/navigation";
import type { Status } from "@/content/site/types";
import { pageHead } from "@/lib/oraone";

// Theme v3 homepage: white ground, ink type, indigo actions, and a built
// product panel (inbox + cited answer + lead details) instead of a photo.
// Copy stays data-driven from src/content/site so the truthful status
// wording (free beta, billing off, channels planned) cannot drift.

const CONTAINER = "mx-auto w-full max-w-[1280px] px-5 sm:px-6 lg:px-8";

const HERO_FEATURES: { icon: LucideIcon; title: string; text: string }[] = [
  {
    icon: FileText,
    title: "Trained on your documents",
    text: "Answers come from the files you upload, with the source cited.",
  },
  {
    icon: MessageSquare,
    title: "Website chat widget",
    text: "One line of code adds the chat bubble to your site.",
  },
  {
    icon: Inbox,
    title: "Conversations and leads, together",
    text: "Every conversation and captured enquiry in one team inbox.",
  },
];

const CAPABILITY_ICONS: LucideIcon[] = [
  Globe,
  BookOpen,
  Inbox,
  MessageSquare,
  PhoneCall,
  Languages,
];

function StatusBadge({ status }: { status: Status }) {
  const available = status === "available" || status === "active" || status === "beta";
  return (
    <span
      className={`inline-flex h-6 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 text-xs font-semibold ring-1 ring-inset ${
        available
          ? "bg-success-soft text-success ring-success/20"
          : "bg-muted text-muted-foreground ring-border"
      }`}
    >
      <span
        className={`size-1.5 rounded-full ${available ? "bg-success" : "bg-muted-foreground"}`}
        aria-hidden="true"
      />
      {STATUS_LABEL[status]}
    </span>
  );
}

function SectionHeading({
  eyebrow,
  title,
  lead,
}: {
  eyebrow: string;
  title: string;
  lead?: string;
}) {
  return (
    <div className="max-w-2xl">
      <p className="text-sm font-semibold text-brand-strong">{eyebrow}</p>
      <h2 className="mt-2 text-[28px] font-bold tracking-[-0.03em] text-balance md:text-[34px]">
        {title}
      </h2>
      {lead ? (
        <p className="mt-3 text-[17px] leading-relaxed text-muted-foreground">{lead}</p>
      ) : null}
    </div>
  );
}

/** Illustrative product panel built in JSX. Generic sample data only, labelled as such. */
function ProductPanel() {
  const nav = [
    { icon: LayoutGrid, label: "Overview" },
    { icon: Bot, label: "Assistants" },
    { icon: BookOpen, label: "Knowledge" },
    { icon: Inbox, label: "Inbox", active: true, badge: "3" },
    { icon: Users, label: "Leads" },
    { icon: Settings, label: "Settings" },
  ];
  const conversations = [
    {
      initials: "WV",
      name: "Website visitor",
      preview: "What time do you open on Saturday?",
      time: "2m",
      active: true,
    },
    {
      initials: "NE",
      name: "New enquiry",
      preview: "Can I book an appointment this week?",
      time: "18m",
    },
    {
      initials: "RV",
      name: "Returning visitor",
      preview: "Where can I find your price list?",
      time: "1h",
    },
  ];
  return (
    <figure
      role="img"
      aria-label="Sample OraOne workspace: a team inbox where the assistant answers a website visitor from an uploaded document, cites the source, and captures the enquiry as a lead. Sample data."
      className="@container min-w-0 overflow-hidden rounded-2xl border border-border bg-background text-left shadow-[0_1px_2px_rgb(10_14_26/0.05),0_24px_48px_-24px_rgb(10_14_26/0.18)]"
    >
      <div aria-hidden="true" className="text-[13px] leading-snug">
        {/* Panel top bar */}
        <div className="flex h-11 items-center gap-3 border-b border-border px-4">
          <span className="flex min-w-0 items-center gap-2 font-semibold">
            <span className="grid size-5 shrink-0 place-items-center rounded bg-brand text-[11px] font-bold text-brand-foreground">
              S
            </span>
            <span className="truncate">Sample workspace</span>
          </span>
          <span className="hidden items-center gap-1.5 text-muted-foreground @[520px]:flex">
            <span className="size-1.5 rounded-full bg-success" />
            Support Assistant
            <span className="font-medium text-success">Live</span>
          </span>
          <span className="ml-auto hidden h-7 w-44 items-center gap-2 rounded-md border border-border px-2.5 text-muted-foreground @[700px]:flex">
            <Search className="size-3.5" />
            Search conversations
          </span>
          <span className="ml-auto rounded-full bg-brand-soft px-2.5 py-1 text-xs font-semibold text-brand-strong @[700px]:ml-0">
            Sample data
          </span>
        </div>

        <div className="flex min-w-0">
          {/* Workspace nav */}
          <div className="hidden w-[118px] shrink-0 flex-col border-r border-border bg-muted/60 p-2.5 @[700px]:flex">
            <ul className="grid gap-0.5">
              {nav.map((item) => (
                <li
                  key={item.label}
                  className={`flex items-center gap-2 rounded-md px-2 py-1.5 font-medium ${
                    item.active ? "bg-brand-soft text-brand-strong" : "text-foreground/75"
                  }`}
                >
                  <item.icon className="size-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                  {item.badge ? (
                    <span className="ml-auto grid size-4.5 place-items-center rounded-full bg-brand text-[11px] font-bold text-brand-foreground">
                      {item.badge}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
            <div className="mt-auto rounded-lg border border-border bg-background p-2.5">
              <p className="font-semibold">Knowledge sources</p>
              <p className="mt-0.5 text-muted-foreground">Your uploaded documents</p>
              <p className="mt-2 font-medium text-brand-strong">Manage →</p>
            </div>
          </div>

          {/* Inbox list */}
          <div className="hidden w-[192px] shrink-0 border-r border-border @[520px]:block">
            <div className="flex items-center justify-between px-3.5 pt-3">
              <p className="font-semibold">Inbox</p>
              <span className="hidden text-muted-foreground @[860px]:block">Website chat</span>
            </div>
            <div className="flex gap-1 px-3.5 pt-2.5">
              <span className="rounded-md bg-muted px-2 py-1 font-medium">All</span>
              <span className="rounded-md px-2 py-1 text-muted-foreground">Unassigned</span>
              <span className="hidden rounded-md px-2 py-1 text-muted-foreground @[860px]:block">
                Assigned
              </span>
            </div>
            <ul className="mt-2">
              {conversations.map((item) => (
                <li
                  key={item.name}
                  className={`border-l-2 px-3.5 py-3 ${
                    item.active ? "border-brand bg-brand-soft" : "border-transparent"
                  }`}
                >
                  <span className="flex items-baseline gap-2">
                    <span className="grid size-6 shrink-0 translate-y-1 place-items-center rounded-full bg-muted text-[10px] font-bold text-muted-foreground ring-1 ring-inset ring-border">
                      {item.initials}
                    </span>
                    <span className="min-w-0 flex-1 truncate font-semibold">{item.name}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">{item.time}</span>
                  </span>
                  <span className="mt-1 block pl-8 text-muted-foreground">{item.preview}</span>
                  <span className="mt-1.5 ml-8 inline-block rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">
                    Website chat
                  </span>
                </li>
              ))}
            </ul>
          </div>

          {/* Conversation */}
          <div className="flex min-w-0 flex-1 flex-col">
            <div className="flex items-center gap-2 border-b border-border px-4 py-3">
              <div className="min-w-0">
                <p className="truncate font-semibold">Website visitor</p>
                <p className="truncate text-muted-foreground">Website chat · Just now</p>
              </div>
              <span className="ml-auto hidden rounded-md border border-border px-2.5 py-1.5 font-medium @[520px]:block">
                Assign
              </span>
              <span className="rounded-md bg-foreground px-2.5 py-1.5 font-medium text-background">
                Reply
              </span>
            </div>
            <div className="grid gap-4 px-4 py-4">
              <div>
                <p className="font-semibold">Website visitor</p>
                <p className="mt-1.5 max-w-[92%] rounded-xl rounded-tl-sm bg-muted px-3.5 py-2.5">
                  Hi, what time do you open on Saturday? And can I book a visit?
                </p>
              </div>
              <div>
                <p className="flex items-center gap-1.5 font-semibold text-brand-strong">
                  <Sparkles className="size-4" />
                  OraOne AI
                </p>
                <div className="mt-1.5 max-w-[92%] rounded-xl rounded-tl-sm border border-border px-3.5 py-2.5">
                  <p>
                    We open at 9:00 AM on Saturdays. Share your name and phone number and the team
                    will confirm a visit time with you.
                  </p>
                  <p className="mt-2.5 flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1.5 rounded-md bg-brand-soft px-2 py-1 font-medium text-brand-strong">
                      <FileText className="size-3.5" />
                      Opening-hours.pdf
                    </span>
                    <span className="text-muted-foreground">Page 1</span>
                  </p>
                </div>
                <p className="mt-1.5 flex items-center gap-1.5 text-muted-foreground">
                  <Check className="size-3.5 text-success" />
                  Answered from your documents
                </p>
              </div>
            </div>
            <div className="mt-auto px-4 pb-4">
              <div className="flex items-center gap-2 rounded-xl border border-border px-3.5 py-2.5 text-muted-foreground">
                <span className="min-w-0 flex-1 truncate">Type a message or assign…</span>
                <span className="rounded-md bg-foreground px-2.5 py-1 font-medium text-background">
                  Send
                </span>
              </div>
              <p className="mt-2 text-muted-foreground">
                The assistant suggests a draft from your documents.
              </p>
            </div>
          </div>

          {/* Lead details */}
          <div className="hidden w-[158px] shrink-0 border-l border-border @[720px]:block">
            <div className="flex items-center justify-between gap-2 px-3.5 py-3">
              <p className="font-semibold">Lead details</p>
              <span className="inline-flex items-center gap-1 rounded-full bg-success-soft px-2 py-0.5 text-xs font-semibold text-success">
                <span className="size-1.5 rounded-full bg-success" />
                New lead
              </span>
            </div>
            <dl className="grid gap-3.5 border-t border-border px-3.5 py-3.5">
              {[
                ["Name", "Shared in chat"],
                ["Contact", "Shared in chat"],
                ["Source", "Website chat"],
                ["Status", "Needs follow-up"],
              ].map(([term, value]) => (
                <div key={term}>
                  <dt className="text-muted-foreground">{term}</dt>
                  <dd className="mt-0.5 font-medium">{value}</dd>
                </div>
              ))}
              <div>
                <dt className="text-muted-foreground">Intent</dt>
                <dd className="mt-1">
                  <span className="rounded bg-muted px-1.5 py-0.5 font-medium">Opening hours</span>
                </dd>
              </div>
            </dl>
            <div className="border-t border-border px-3.5 py-3.5">
              <p className="font-semibold">Notes</p>
              <p className="mt-2 rounded-lg border border-border px-2.5 py-2 text-muted-foreground">
                Add a note about this lead…
              </p>
              <p className="mt-2.5 flex items-center justify-center gap-1.5 rounded-lg border border-border py-2 font-medium">
                <Plus className="size-4" />
                Create lead
              </p>
              <p className="mt-2.5 text-center font-medium text-brand-strong">View all leads →</p>
            </div>
          </div>
        </div>
      </div>
    </figure>
  );
}

function HomePage() {
  const home = homePage;
  const { hero } = home;

  return (
    <SiteLayout>
      {/* Hero */}
      <section className="border-b border-border">
        <div
          className={`${CONTAINER} grid items-start gap-8 py-10 md:py-14 lg:grid-cols-[minmax(0,400px)_minmax(0,1fr)] lg:gap-10 lg:py-12`}
        >
          <div className="min-w-0">
            <p className="inline-flex items-center gap-2 text-sm font-semibold text-brand-strong">
              <span className="size-1.5 rounded-full bg-success" aria-hidden="true" />
              {home.eyebrow}
            </p>
            <h1 className="mt-4 text-[38px] leading-[1.04] font-bold tracking-[-0.035em] text-balance sm:text-5xl lg:text-[52px]">
              {hero.title}
            </h1>
            <p className="mt-4 text-[17px] leading-relaxed text-muted-foreground">{hero.lead}</p>
            <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
              <Button asChild size="lg" className="h-12 rounded-lg px-6 text-base font-semibold">
                <Link to={hero.primary.to}>
                  {hero.primary.label}
                  <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
              {hero.secondary ? (
                <Link
                  to={hero.secondary.to}
                  className="inline-flex h-12 items-center gap-2 px-2 text-base font-semibold underline decoration-border underline-offset-4 transition-colors hover:text-brand-strong hover:decoration-brand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  {hero.secondary.label}
                  <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
              ) : null}
            </div>
            {hero.note ? (
              <p className="mt-4 max-w-md text-[15px] leading-relaxed text-muted-foreground">
                {hero.note}
              </p>
            ) : null}
            <ul className="mt-7 grid gap-4 border-t border-border pt-6">
              {HERO_FEATURES.map((feature) => (
                <li key={feature.title} className="flex gap-3.5">
                  <IconTile icon={feature.icon} />
                  <span>
                    <span className="block font-semibold">{feature.title}</span>
                    <span className="mt-0.5 block leading-relaxed text-muted-foreground">
                      {feature.text}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
          <ProductPanel />
        </div>
      </section>

      {/* How it works */}
      <section className="py-12 md:py-16">
        <div className={CONTAINER}>
          <SectionHeading
            eyebrow="How it works"
            title="From your documents to a working assistant"
            lead="No developer needed. Test the answers yourself before anything goes live on your site."
          />
          <ol className="mt-8 grid gap-4 md:grid-cols-3">
            {home.steps.map((step, index) => (
              <li key={step.title} className="rounded-xl border border-border bg-background p-5">
                <span className="grid size-9 place-items-center rounded-full bg-brand-soft font-bold text-brand-strong">
                  {index + 1}
                </span>
                <h3 className="mt-4 text-lg font-semibold tracking-[-0.02em]">{step.title}</h3>
                <p className="mt-2.5 leading-relaxed text-muted-foreground">{step.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* Capabilities with honest status */}
      <section className="border-y border-border bg-muted/60 py-12 md:py-16">
        <div className={CONTAINER}>
          <SectionHeading
            eyebrow="Capabilities"
            title="What works today — and what is planned"
            lead="Every capability is labelled with its real status. Planned channels need setup and testing before they can go live."
          />
          <ul className="mt-8 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {home.capabilities.map((item, index) => {
              const Icon = CAPABILITY_ICONS[index] ?? MessageSquare;
              return (
                <li
                  key={item.title}
                  className="flex flex-col rounded-xl border border-border bg-background p-5"
                >
                  <div className="flex items-start justify-between gap-3">
                    <IconTile icon={Icon} />
                    <StatusBadge status={item.status} />
                  </div>
                  <h3 className="mt-4 text-lg font-semibold tracking-[-0.02em]">{item.title}</h3>
                  <p className="mt-2.5 leading-relaxed text-muted-foreground">{item.text}</p>
                </li>
              );
            })}
          </ul>
        </div>
      </section>

      {/* Illustrative use cases */}
      <section className="py-12 md:py-16">
        <div className={CONTAINER}>
          <SectionHeading
            eyebrow="Use cases"
            title="Built for businesses that answer the same questions daily"
            lead="Illustrative examples of the intended workflow — not customers or results."
          />
          <ul className="mt-8 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {home.useCases.map((item, index) => (
              <li
                key={item.industry}
                className="overflow-hidden rounded-xl border border-border bg-background"
              >
                <img
                  src={BUSINESS_PHOTOS[index % BUSINESS_PHOTOS.length]!.src}
                  alt={BUSINESS_PHOTOS[index % BUSINESS_PHOTOS.length]!.alt}
                  width={960}
                  height={640}
                  loading="lazy"
                  decoding="async"
                  className="aspect-[16/9] w-full object-cover"
                />
                <div className="p-5">
                  <h3 className="text-lg font-semibold tracking-[-0.02em]">{item.industry}</h3>
                  <p className="mt-2.5 leading-relaxed text-muted-foreground">{item.problem}.</p>
                  <dl className="mt-5 grid gap-3.5 border-t border-border pt-5">
                    <div>
                      <dt className="text-sm font-semibold text-brand-strong">Assistant</dt>
                      <dd className="mt-1 leading-relaxed text-muted-foreground">
                        {item.assistant}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-sm font-semibold">Your team</dt>
                      <dd className="mt-1 leading-relaxed text-muted-foreground">{item.team}</dd>
                    </div>
                  </dl>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* FAQ */}
      <section className="border-t border-border py-12 md:py-16">
        <div className={`${CONTAINER} grid gap-10 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)]`}>
          <SectionHeading
            eyebrow="Questions"
            title="Straight answers"
            lead="What works, what it costs, and what is still on the roadmap."
          />
          <div className="min-w-0">
            {home.faqs.map((faq) => (
              <details key={faq.q} className="group border-b border-border first:border-t">
                <summary className="flex min-h-14 cursor-pointer list-none items-center justify-between gap-4 py-4 text-lg font-semibold tracking-[-0.01em] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
                  {faq.q}
                  <Plus
                    className="size-5 shrink-0 text-muted-foreground transition-transform group-open:rotate-45"
                    aria-hidden="true"
                  />
                </summary>
                <p className="max-w-2xl pb-6 leading-relaxed text-muted-foreground">{faq.a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      {/* Closing CTA */}
      <section className="border-t border-border bg-muted/60 py-12 md:py-16">
        <div className={`${CONTAINER} text-center`}>
          <h2 className="mx-auto max-w-2xl text-3xl font-bold tracking-[-0.03em] text-balance md:text-[34px]">
            {home.cta.title}
          </h2>
          <p className="mx-auto mt-4 max-w-2xl text-lg leading-relaxed text-muted-foreground">
            {home.cta.text}
          </p>
          <div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row">
            <Button asChild size="lg" className="h-12 rounded-lg px-6 text-base font-semibold">
              <Link to={home.cta.primary.to}>
                {home.cta.primary.label}
                <ArrowRight aria-hidden="true" />
              </Link>
            </Button>
            {hero.secondary ? (
              <Button
                asChild
                size="lg"
                variant="outline"
                className="h-12 rounded-lg px-6 text-base font-semibold"
              >
                <Link to={hero.secondary.to}>{hero.secondary.label}</Link>
              </Button>
            ) : null}
          </div>
          <p className="mt-5 text-muted-foreground">
            Billing is off during the beta — no payment details are collected.
          </p>
        </div>
      </section>
    </SiteLayout>
  );
}

export const Route = createFileRoute("/")({
  head: () => pageHead("OraOne — AI chat assistant for your website", "/"),
  component: HomePage,
});
