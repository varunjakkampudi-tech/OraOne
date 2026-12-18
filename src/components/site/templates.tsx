import { lazy, Suspense, useState, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import {
  ArrowRight,
  BookOpen,
  Check,
  CircleCheck,
  Clock,
  Hammer,
  MessageSquare,
  Sparkles,
  Users,
  Waypoints,
  Zap,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageSkeleton } from "@/components/oraone/loading";
import { DOCS_TREE, STATUS_LABEL } from "@/content/site/navigation";
import { PORTFOLIO } from "@/content/site/portfolio";
import type {
  ArticlePage,
  Capability,
  DocsPage,
  Faq,
  FormPage,
  HubPage,
  LandingPage,
  Link as SiteLink,
  ListPage,
  PricingPage,
  ProductPage,
  SitePage,
  Status,
  Step,
  UseCase,
} from "@/content/site/types";
import { SiteLayout } from "./SiteLayout";
import { CONTAINER, PRIMARY_CTA, SECONDARY_CTA, SECTION_Y } from "./layout";
import { capabilityIcon, industryIcon, productIcon, stepIcon } from "./icons";
import { IconTile } from "./IconTile";
import { solutionImage } from "./images";

// One template per page kind. Every page uses the same container, spacing, type scale and
// status labels, so the public site reads as one product.

const STATUS_ICON: Record<Status, typeof CircleCheck> = {
  available: CircleCheck,
  active: Hammer,
  beta: Sparkles,
  "in-development": Hammer,
  planned: Clock,
  vision: Waypoints,
};

const STATUS_STYLE: Record<Status, string> = {
  available: "bg-primary/10 text-primary ring-primary/25",
  active: "bg-primary/10 text-primary ring-primary/25",
  beta: "bg-primary/10 text-primary ring-primary/25",
  "in-development": "bg-muted text-foreground/80 ring-border",
  planned: "bg-muted text-muted-foreground ring-border",
  vision: "bg-background text-muted-foreground ring-border ring-dashed",
};

export function StatusBadge({ status }: { status: Status }) {
  const Icon = STATUS_ICON[status];
  return (
    <span
      className={`inline-flex h-6 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 text-[13px] font-medium ring-1 ring-inset ${STATUS_STYLE[status]}`}
    >
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      {STATUS_LABEL[status]}
    </span>
  );
}

export function Eyebrow({ children }: { children: ReactNode; dark?: boolean }) {
  return (
    <p className="text-[13px] font-semibold uppercase tracking-[0.08em] text-primary">{children}</p>
  );
}

export function Section({
  id,
  eyebrow,
  title,
  lead,
  children,
  muted = false,
}: {
  id?: string;
  eyebrow?: string;
  title?: string;
  lead?: string;
  children: ReactNode;
  muted?: boolean;
}) {
  return (
    <section
      id={id}
      className={`scroll-mt-20 ${SECTION_Y} ${muted ? "border-y border-border bg-muted/30" : ""}`}
    >
      <div className={CONTAINER}>
        {title && (
          <div className="max-w-2xl">
            {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
            <h2 className="mt-3 text-[32px] font-semibold leading-[1.12] tracking-[-0.025em] text-balance md:text-[40px]">
              {title}
            </h2>
            {lead && <p className="mt-4 text-lg leading-relaxed text-muted-foreground">{lead}</p>}
          </div>
        )}
        <div className={title ? "mt-12" : ""}>{children}</div>
      </div>
    </section>
  );
}

export function PrimaryLink({ link }: { link: SiteLink }) {
  return (
    <Button asChild size="lg" className="h-11 rounded-lg px-5 text-[15px] font-medium shadow-none">
      <Link to={link.to}>
        {link.label}
        <ArrowRight aria-hidden="true" />
      </Link>
    </Button>
  );
}

export function SecondaryLink({ link }: { link: SiteLink; dark?: boolean }) {
  return (
    <Button
      asChild
      variant="outline"
      size="lg"
      className="h-11 rounded-lg bg-background px-5 text-[15px] font-medium shadow-none hover:bg-muted/60"
    >
      <Link to={link.to}>{link.label}</Link>
    </Button>
  );
}

/** A visitor conversation on a website, with example data. Shows the cited answer and the saved lead. */
export function ChatDemo() {
  return (
    <figure
      className="overflow-hidden rounded-xl border border-border bg-background text-foreground shadow-[0_20px_50px_-24px_rgb(10_14_26/0.25)]"
      aria-label="Example visitor conversation on a clinic website, using sample data"
    >
      <figcaption className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/30 px-5 py-3.5">
        <span className="flex items-center gap-2.5 font-semibold">
          <span className="grid size-8 place-items-center rounded-full bg-primary text-primary-foreground">
            <MessageSquare className="size-4" aria-hidden="true" />
          </span>
          Clinic website chat
        </span>
        <span className="rounded-full bg-accent px-2.5 py-1 text-xs font-semibold uppercase tracking-wide text-foreground/80">
          Sample data
        </span>
      </figcaption>
      <div className="flex flex-col gap-4 p-5 text-base leading-relaxed sm:p-6">
        <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-primary-foreground">
          What are your opening hours on Saturday?
        </p>
        <div className="max-w-[90%]">
          <p className="rounded-2xl rounded-bl-sm bg-muted px-4 py-2.5">
            We are open from 9am to 1pm on Saturdays.
          </p>
          <p className="mt-1.5 flex items-center gap-1.5 pl-1 text-sm text-muted-foreground">
            <BookOpen className="size-3.5" aria-hidden="true" />
            Source: clinic FAQ
          </p>
        </div>
        <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-primary-foreground">
          Can I book a clean and check-up?
        </p>
        <p className="max-w-[90%] rounded-2xl rounded-bl-sm bg-muted px-4 py-2.5">
          I can take your name, phone number and a preferred time. The team confirms the booking.
        </p>
        <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-primary-foreground">
          This is Visitor A. Call me on 555 0100 on Saturday morning.
        </p>
        <div className="mt-1 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/30 bg-primary/5 px-4 py-3">
          <span className="flex items-center gap-2 font-medium">
            <CircleCheck className="size-5 text-primary" aria-hidden="true" />
            Lead saved to the team inbox
          </span>
          <span className="rounded-full bg-primary px-2.5 py-0.5 text-xs font-semibold text-primary-foreground">
            New
          </span>
        </div>
      </div>
    </figure>
  );
}

export function Hero({
  eyebrow,
  title,
  lead,
  primary,
  secondary,
  note,
  visual,
}: {
  eyebrow?: string;
  title: string;
  lead: string;
  primary: SiteLink;
  secondary?: SiteLink | undefined;
  note?: string | undefined;
  visual?: ReactNode;
}) {
  return (
    <section className="border-b border-border bg-background text-foreground">
      <div
        className={`${CONTAINER} grid items-center gap-12 py-16 md:py-24 lg:grid-cols-12 lg:py-28`}
      >
        <div className="min-w-0 lg:col-span-6">
          {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
          <h1 className="mt-5 text-[40px] font-semibold leading-[1.06] tracking-[-0.03em] text-balance sm:text-5xl lg:text-[56px]">
            {title}
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-muted-foreground md:text-xl">
            {lead}
          </p>
          <div className="mt-9 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <PrimaryLink link={primary} />
            {secondary && <SecondaryLink link={secondary} />}
          </div>
          {note && (
            <p className="mt-6 max-w-xl text-sm leading-relaxed text-muted-foreground">{note}</p>
          )}
        </div>
        <div className="min-w-0 lg:col-span-6">{visual ?? <ChatDemo />}</div>
      </div>
    </section>
  );
}

export function CapabilityGrid({ items }: { items: Capability[] }) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <li
          key={item.title}
          className="flex flex-col gap-4 rounded-xl border border-border bg-background p-6 transition-colors hover:border-primary/30"
        >
          <div className="flex items-start justify-between gap-3">
            <IconTile icon={capabilityIcon(item.title)} />
            <StatusBadge status={item.status} />
          </div>
          <h3 className="text-lg font-semibold tracking-tight">{item.title}</h3>
          <p className="text-[15px] leading-relaxed text-muted-foreground">{item.text}</p>
        </li>
      ))}
    </ul>
  );
}

const FEATURE_TITLES = new Set([
  "Website chat",
  "Answers from your documents",
  "Team inbox and leads",
]);

/** Compact, real-looking interface previews for the feature cards. Example data only. */
function FeaturePreview({ title }: { title: string }) {
  if (title === "Website chat") {
    return (
      <div className="flex h-full flex-col justify-between gap-4 p-5" aria-hidden="true">
        <div className="space-y-3">
          <p className="text-sm font-semibold text-foreground">Clinic website chat</p>
          <p className="max-w-[85%] rounded-2xl rounded-bl-sm bg-muted px-3 py-2 text-sm text-foreground">
            Do you open on Saturdays?
          </p>
          <div className="max-w-[90%]">
            <p className="rounded-2xl rounded-bl-sm bg-primary px-3 py-2 text-sm text-primary-foreground">
              Yes, from 9am to 1pm.
            </p>
            <p className="mt-1 pl-1 text-xs text-muted-foreground">
              Source: Clinic information.pdf
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 rounded-full border border-border px-3 py-1.5">
          <span className="flex-1 text-sm text-muted-foreground">Type a message</span>
          <span className="size-6 rounded-full bg-primary" />
        </div>
      </div>
    );
  }
  if (title === "Answers from your documents") {
    const files = [
      ["Clinic information.pdf", "Indexed"],
      ["Treatments and prices.docx", "Indexed"],
      ["FAQ.txt", "Processing"],
    ];
    return (
      <div className="flex h-full flex-col gap-3 p-5" aria-hidden="true">
        <div className="flex items-center justify-between">
          <p className="text-sm font-semibold text-foreground">Knowledge</p>
          <span className="rounded-md border border-border px-2 py-0.5 text-xs text-muted-foreground">
            3 files
          </span>
        </div>
        <ul className="grid gap-2">
          {files.map(([name, state]) => (
            <li
              key={name}
              className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2 text-sm"
            >
              <span className="truncate text-foreground">{name}</span>
              <span className="shrink-0 text-xs text-muted-foreground">{state}</span>
            </li>
          ))}
        </ul>
        <p className="mt-auto rounded-lg bg-muted px-3 py-2 text-xs text-foreground/85">
          Answers cite the file they came from.
        </p>
      </div>
    );
  }
  if (title === "Team inbox and leads") {
    const rows = [
      ["Visitor A", "Lead: Saturday morning", "New", "10:24"],
      ["Visitor B", "Do you accept new patients?", "Answered", "Yesterday"],
      ["Visitor C", "Opening hours on Saturdays", "Answered", "Yesterday"],
      ["Visitor D", "Is there parking at the clinic?", "Answered", "Mon"],
    ];
    return (
      <div className="flex h-full flex-col gap-3 p-5" aria-hidden="true">
        <p className="text-sm font-semibold text-foreground">Inbox</p>
        <ul className="grid gap-2">
          {rows.map(([name, text, status, time], index) => (
            <li
              key={name}
              className={`flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2 text-sm ${index === 0 ? "bg-primary/5" : ""}`}
            >
              <span className="min-w-0">
                <span className="block font-medium text-foreground">{name}</span>
                <span className="block truncate text-muted-foreground">{text}</span>
              </span>
              <span className="flex shrink-0 flex-col items-end gap-1 text-xs text-muted-foreground">
                <span
                  className={`rounded-full px-2 py-0.5 ${status === "New" ? "bg-primary/10 text-foreground ring-1 ring-inset ring-primary/30" : "bg-muted text-foreground"}`}
                >
                  {status}
                </span>
                {time}
              </span>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return null;
}

function FeatureRows({ items }: { items: Capability[] }) {
  return (
    <ul className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <li
          key={item.title}
          className="flex min-w-0 flex-col gap-5 rounded-xl border border-border bg-background p-5 sm:last:col-span-2 lg:last:col-span-1"
        >
          <div className="overflow-hidden rounded-lg border border-border bg-muted/30">
            <FeaturePreview title={item.title} />
          </div>
          <div>
            <StatusBadge status={item.status} />
            <h3 className="mt-3 text-xl font-semibold tracking-tight">{item.title}</h3>
            <p className="mt-2 text-[17px] leading-relaxed text-foreground/80">{item.text}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="grid gap-4 md:grid-cols-3">
      {steps.map((step, index) => (
        <li
          key={step.title}
          className="relative flex flex-col gap-4 rounded-xl border border-border bg-background p-6"
        >
          <div className="flex items-center gap-3">
            <IconTile icon={stepIcon(index)} tone="muted" />
            <span className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
              Step {index + 1}
            </span>
          </div>
          <h3 className="text-xl font-semibold">{step.title}</h3>
          <p className="text-[17px] leading-relaxed text-muted-foreground">{step.text}</p>
        </li>
      ))}
    </ol>
  );
}

export function UseCaseGrid({ items }: { items: UseCase[] }) {
  return (
    <ul className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => {
        return (
          <li
            key={item.industry}
            className="flex flex-col rounded-xl border border-border bg-background p-6 md:last:col-span-2 lg:last:col-span-1"
          >
            <div className="flex flex-1 flex-col gap-3">
              <p className="text-sm font-semibold uppercase tracking-wide text-primary">
                {item.industry}
              </p>
              <h3 className="text-xl font-semibold leading-snug">{item.problem}</h3>
              <p className="text-[17px] leading-relaxed text-muted-foreground">
                <span className="font-medium text-foreground">The assistant </span>
                {item.assistant}
              </p>
              <p className="text-[17px] leading-relaxed text-muted-foreground">
                <span className="font-medium text-foreground">Your team </span>
                {item.team}
              </p>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function Faqs({ items }: { items: Faq[] }) {
  return (
    <div className="border-t border-border">
      {items.map((item) => (
        <details key={item.q} className="group border-b border-border py-2">
          <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-4 rounded-md py-2 text-base font-medium tracking-tight focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
            {item.q}
            <span
              aria-hidden="true"
              className="text-2xl leading-none text-muted-foreground transition-transform group-open:rotate-45"
            >
              +
            </span>
          </summary>
          <p className="max-w-2xl pb-4 text-[15px] leading-relaxed text-muted-foreground">
            {item.a}
          </p>
        </details>
      ))}
    </div>
  );
}

/** Today vs roadmap, one row per capability, with an honest status on each. */
export function ProductFamily({ id = "roadmap" }: { id?: string; dark?: boolean }) {
  const muted = "text-muted-foreground";
  const box = "border-border bg-background";
  const groups: { title: string; note: string; items: typeof PORTFOLIO }[] = [
    {
      title: "Available today",
      note: "The website chat assistant, in free beta. Sign-up is closed until legal approval — request access to join the beta.",
      items: PORTFOLIO.filter((p) => p.status === "active"),
    },
    {
      title: "Roadmap — not live yet",
      note: "Planned, in no promised order and with no dates. WhatsApp, voice and Telugu each need setup and testing first.",
      items: PORTFOLIO.filter((p) => p.status === "planned"),
    },
    {
      title: "Longer term",
      note: "Where the platform may head after the roadmap above.",
      items: PORTFOLIO.filter((p) => p.status === "vision"),
    },
  ];
  return (
    <section
      id={id}
      className={`scroll-mt-20 border-y border-border bg-muted/30 ${SECTION_Y}`}
      aria-labelledby={`${id}-heading`}
    >
      <div className={CONTAINER}>
        <div className="max-w-2xl">
          <Eyebrow>Roadmap</Eyebrow>
          <h2
            id={`${id}-heading`}
            className="mt-3 text-[32px] font-semibold leading-[1.12] tracking-[-0.025em] text-balance md:text-[40px]"
          >
            What works today — and what is only planned
          </h2>
          <p className={`mt-4 text-lg leading-relaxed ${muted}`}>
            We would rather label things honestly than sell you a roadmap. Anything not yet
            available says so.
          </p>
        </div>
        <div className="mt-10 grid gap-10">
          {groups.map((group) => (
            <div key={group.title}>
              <h3 className="text-lg font-semibold">{group.title}</h3>
              <p className={`mt-1 max-w-2xl text-base leading-relaxed ${muted}`}>{group.note}</p>
              <ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {group.items.map((product) => (
                  <li
                    key={product.id}
                    className={`flex items-start gap-3 rounded-xl border p-5 ${box}`}
                  >
                    <IconTile
                      icon={productIcon(product.id)}
                      tone={product.status === "active" ? "brand" : "muted"}
                    />
                    <div className="min-w-0 flex-1">
                      <Link
                        to={product.id === 1 ? "/products/ai-chat" : "/roadmap"}
                        className="font-semibold underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                      >
                        {product.capability}
                      </Link>
                      <p className={`mt-1 text-[15px] leading-relaxed ${muted}`}>
                        {product.summary}
                      </p>
                      <div className="mt-2">
                        <StatusBadge status={product.status} />
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

export function CtaBand({
  title,
  text,
  primary,
}: {
  title: string;
  text: string;
  primary: SiteLink;
}) {
  return (
    <section className="py-16 md:py-24">
      <div className={CONTAINER}>
        <div className="rounded-2xl border border-primary/15 bg-primary/[0.04] p-8 md:p-12">
          <div className="flex flex-col items-start justify-between gap-8 lg:flex-row lg:items-center">
            <div className="max-w-2xl">
              <h2 className="text-[32px] font-semibold leading-[1.12] tracking-[-0.025em] text-balance md:text-[40px]">
                {title}
              </h2>
              <p className="mt-3 text-lg leading-relaxed text-muted-foreground">{text}</p>
            </div>
            <div className="flex shrink-0 flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
              <PrimaryLink link={primary} />
              <SecondaryLink link={SECONDARY_CTA} />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

/** The team view of the same booking conversation shown in the hero: the thread and the captured lead. Example data only. */
export function InboxPreview() {
  const rows = [
    { q: "Can I book a clean and check-up?", status: "Lead", time: "08:52", active: true },
    {
      q: "What are your opening hours on Saturday?",
      status: "Answered",
      time: "09:14",
      active: false,
    },
    { q: "Do you accept new patients?", status: "Answered", time: "Yesterday", active: false },
  ];
  return (
    <figure
      className="overflow-hidden rounded-xl border border-border bg-background shadow-[0_20px_50px_-24px_rgb(10_14_26/0.25)]"
      aria-label="Example team inbox showing the booking conversation and the captured lead"
    >
      <div className="grid md:grid-cols-2 lg:grid-cols-12">
        <ul className="border-b border-border md:border-b-0 md:border-r lg:col-span-4">
          <li className="flex items-center justify-between gap-2 px-5 py-4">
            <span className="text-sm font-semibold text-foreground">Conversations</span>
            <span className="rounded-full bg-accent px-2.5 py-1 text-xs font-semibold uppercase tracking-wide text-foreground/80">
              Sample data
            </span>
          </li>
          {rows.map((row) => (
            <li
              key={row.q}
              className={`border-t border-border px-5 py-4 ${row.active ? "bg-primary/5" : ""}`}
            >
              <p className="text-base md:text-[15px] font-medium text-foreground">{row.q}</p>
              <div className="mt-1 flex items-center justify-between text-xs text-muted-foreground">
                <span>{row.status}</span>
                <span>{row.time}</span>
              </div>
            </li>
          ))}
        </ul>
        <div className="hidden flex-col gap-3 p-6 lg:col-span-5 lg:flex">
          <p className="text-sm font-semibold text-foreground">Clinic website chat</p>
          <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-base text-primary-foreground">
            Can I book a clean and check-up?
          </p>
          <p className="max-w-[85%] rounded-2xl rounded-bl-sm bg-muted px-4 py-2.5 text-base text-foreground">
            I can take your name, phone number and a preferred time.
          </p>
          <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-base text-primary-foreground">
            This is Visitor A. Call me on 555 0100 on Saturday morning.
          </p>
          <p className="max-w-[85%] rounded-2xl rounded-bl-sm bg-muted px-4 py-2.5 text-base text-foreground">
            Thanks, Visitor A. The team will confirm your Saturday appointment.
          </p>
        </div>
        <aside className="border-t border-border p-6 md:border-l md:border-t-0 lg:col-span-3">
          <p className="text-sm font-semibold text-foreground">Captured lead</p>
          <dl className="mt-4 grid gap-3 text-sm">
            <div>
              <dt className="text-muted-foreground">Name</dt>
              <dd className="font-medium text-foreground">Visitor A</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Phone</dt>
              <dd className="font-medium text-foreground">555 0100</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Preferred time</dt>
              <dd className="font-medium text-foreground">Saturday morning</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Status</dt>
              <dd className="mt-1">
                <span className="rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-semibold text-foreground ring-1 ring-inset ring-primary/30">
                  Awaiting team confirmation
                </span>
              </dd>
            </div>
          </dl>
        </aside>
      </div>
    </figure>
  );
}

export function Showcase() {
  return (
    <Section
      eyebrow="Team inbox"
      title="From the chat to the team inbox"
      lead="The same example conversation, from your team's side: every chat and captured lead in one place. Sample data — not a real customer."
    >
      <InboxPreview />
    </Section>
  );
}

function LandingTemplate({ page }: { page: LandingPage }) {
  const featured = page.capabilities.filter((c) => FEATURE_TITLES.has(c.title));
  const rest = page.capabilities.filter((c) => !FEATURE_TITLES.has(c.title));
  return (
    <>
      <Hero
        eyebrow={page.eyebrow}
        title={page.hero.title}
        lead={page.hero.lead}
        primary={page.hero.primary}
        secondary={page.hero.secondary}
        note={page.hero.note}
        visual={<ChatDemo />}
      />
      <Section
        eyebrow="What it does today"
        title="Answers from your documents. Leads in your inbox."
        lead="One focused product, working today in free beta — not a bundle of promises. Each capability below carries its real status."
        muted
      >
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            {
              icon: Zap,
              title: "Answered straight away",
              text: "Visitors get an answer from your content as soon as they ask, at any hour.",
            },
            {
              icon: BookOpen,
              title: "Grounded, with sources",
              text: "Replies cite the document they came from, and say so when your documents do not cover a question.",
            },
            {
              icon: Users,
              title: "Leads captured in the chat",
              text: "Name, contact details and what they need — collected while the visitor is still on the page.",
            },
            {
              icon: MessageSquare,
              title: "One team inbox",
              text: "Every conversation and enquiry with its history, so nothing depends on one person's phone.",
            },
          ].map((item) => (
            <li
              key={item.title}
              className="flex flex-col gap-3 rounded-xl border border-border bg-background p-6"
            >
              <span className="flex size-10 items-center justify-center rounded-lg bg-primary/10 text-primary ring-1 ring-inset ring-primary/15">
                <item.icon className="size-5" aria-hidden="true" />
              </span>
              <h3 className="text-lg font-semibold">{item.title}</h3>
              <p className="text-base leading-relaxed text-muted-foreground">{item.text}</p>
            </li>
          ))}
        </ul>
      </Section>
      {page.steps.length > 0 && (
        <Section
          eyebrow="How it works"
          title="Live on your site in three steps"
          lead="No developer needed for the standard setup — one line of code. Test everything before you publish."
        >
          <Steps steps={page.steps} />
        </Section>
      )}
      {featured.length > 0 && (
        <Section
          eyebrow="The product"
          title="Built around the questions customers actually ask"
          lead="The three parts that work together today: the chat on your site, answers from your documents, and the inbox behind them."
          muted
        >
          <FeatureRows items={featured} />
          {rest.length > 0 && (
            <div className="mt-6">
              <CapabilityGrid items={rest} />
            </div>
          )}
        </Section>
      )}
      {page.showcase && <Showcase />}
      {page.useCases.length > 0 && (
        <Section
          eyebrow="Examples"
          title="Where it helps"
          lead="Illustrative examples of how a business might use an assistant. They describe the intended workflow, not real customers or results."
          muted
        >
          <UseCaseGrid items={page.useCases.slice(0, 3)} />
        </Section>
      )}
      <ProductFamily />
      {page.faqs.length > 0 && (
        <Section eyebrow="FAQ" title="Common questions">
          <div className="max-w-3xl">
            <Faqs items={page.faqs} />
          </div>
        </Section>
      )}
      <CtaBand title={page.cta.title} text={page.cta.text} primary={page.cta.primary} />
    </>
  );
}

// Every non-landing kind lives in templates-more.tsx, loaded on demand so the
// landing page does not pay for pricing/docs/article/form templates.
const MoreTemplate = lazy(() =>
  import("./templates-more").then((m) => ({ default: m.MoreTemplate })),
);

/** Renders any public page from its content record. */
export function SiteTemplate({ page }: { page: SitePage }) {
  const body =
    page.kind === "landing" ? (
      <LandingTemplate page={page} />
    ) : (
      <Suspense fallback={<PageSkeleton />}>
        <MoreTemplate page={page} />
      </Suspense>
    );
  return <SiteLayout>{body}</SiteLayout>;
}
