import { useState, type ReactNode } from "react";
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
import {
  CONTAINER,
  CONTACT_EMAIL,
  PRIMARY_CTA,
  PRIVACY_EMAIL,
  SECONDARY_CTA,
  SECTION_Y,
  SECURITY_EMAIL,
  SUPPORT_EMAIL,
} from "./layout";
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
  available: "bg-primary/10 text-foreground ring-primary/40",
  active: "bg-primary text-primary-foreground ring-primary",
  beta: "bg-primary/10 text-foreground ring-primary/40",
  "in-development": "bg-accent text-foreground ring-border",
  planned: "bg-muted text-foreground/80 ring-border",
  vision: "bg-background text-foreground/70 ring-border ring-dashed",
};

export function StatusBadge({ status }: { status: Status }) {
  const Icon = STATUS_ICON[status];
  return (
    <span
      className={`inline-flex h-7 items-center gap-1.5 whitespace-nowrap rounded-full px-3 text-sm font-medium ring-1 ring-inset ${STATUS_STYLE[status]}`}
    >
      <Icon className="size-4 shrink-0" aria-hidden="true" />
      {STATUS_LABEL[status]}
    </span>
  );
}

function Eyebrow({ children, dark = false }: { children: ReactNode; dark?: boolean }) {
  return (
    <p
      className={`text-sm font-semibold uppercase tracking-wider ${dark ? "text-primary" : "text-primary"}`}
    >
      {children}
    </p>
  );
}

function Section({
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
    <section id={id} className={`scroll-mt-20 ${SECTION_Y} ${muted ? "bg-muted/40" : ""}`}>
      <div className={CONTAINER}>
        {title && (
          <div className="max-w-2xl">
            {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
            <h2 className="mt-3 text-3xl font-bold tracking-tight text-balance md:text-4xl">
              {title}
            </h2>
            {lead && <p className="mt-4 text-lg leading-relaxed text-foreground/75">{lead}</p>}
          </div>
        )}
        <div className={title ? "mt-10" : ""}>{children}</div>
      </div>
    </section>
  );
}

function PrimaryLink({ link }: { link: SiteLink }) {
  return (
    <Button asChild size="lg" className="h-12 px-6 text-base">
      <Link to={link.to}>
        {link.label}
        <ArrowRight aria-hidden="true" />
      </Link>
    </Button>
  );
}

function SecondaryLink({ link, dark = false }: { link: SiteLink; dark?: boolean }) {
  return (
    <Button
      asChild
      variant="outline"
      size="lg"
      className={`h-12 px-6 text-base ${dark ? "border-background/40 bg-transparent text-background hover:bg-background/10 hover:text-background" : ""}`}
    >
      <Link to={link.to}>{link.label}</Link>
    </Button>
  );
}

/** A visitor conversation on a website, with example data. Shows the cited answer and the saved lead. */
function ChatDemo() {
  return (
    <figure
      className="overflow-hidden rounded-3xl border border-border bg-background text-foreground shadow-2xl"
      aria-label="Example visitor conversation on a clinic website, using sample data"
    >
      <figcaption className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/50 px-5 py-3.5">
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
          <p className="mt-1.5 flex items-center gap-1.5 pl-1 text-sm text-foreground/70">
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

function Hero({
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
    <section className="relative isolate overflow-hidden bg-foreground text-background">
      <div
        aria-hidden="true"
        className="absolute inset-0 -z-10 bg-[radial-gradient(55%_75%_at_88%_8%,color-mix(in_oklch,var(--primary)_38%,transparent),transparent_70%),radial-gradient(45%_60%_at_4%_96%,color-mix(in_oklch,var(--primary)_22%,transparent),transparent_70%)]"
      />
      <div
        className={`${CONTAINER} grid items-center gap-12 py-14 md:py-20 lg:grid-cols-12 lg:py-24`}
      >
        <div className="min-w-0 lg:col-span-6">
          {eyebrow && (
            <p className="inline-flex max-w-full flex-wrap items-center gap-2 rounded-full border border-background/25 bg-background/10 px-3.5 py-1.5 text-sm font-semibold">
              <span className="size-1.5 shrink-0 rounded-full bg-primary" aria-hidden="true" />
              {eyebrow}
            </p>
          )}
          <h1 className="mt-6 text-4xl font-bold leading-[1.08] tracking-tight text-balance sm:text-5xl xl:text-6xl">
            {title}
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-background/80 md:text-xl">
            {lead}
          </p>
          <div className="mt-9 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <Button
              asChild
              size="lg"
              className="h-12 bg-brand px-6 text-base font-semibold text-brand-foreground hover:bg-brand/90"
            >
              <Link to={primary.to}>
                {primary.label}
                <ArrowRight aria-hidden="true" />
              </Link>
            </Button>
            {secondary && <SecondaryLink link={secondary} dark />}
          </div>
          {note && (
            <p className="mt-6 max-w-xl text-base leading-relaxed text-background/70">{note}</p>
          )}
        </div>
        <div className="min-w-0 lg:col-span-6">{visual ?? <ChatDemo />}</div>
      </div>
    </section>
  );
}

function CapabilityGrid({ items }: { items: Capability[] }) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <li
          key={item.title}
          className="flex flex-col gap-4 rounded-xl border border-border bg-background p-6 shadow-sm transition-shadow hover:shadow-md"
        >
          <div className="flex items-start justify-between gap-3">
            <IconTile icon={capabilityIcon(item.title)} />
            <StatusBadge status={item.status} />
          </div>
          <h3 className="text-xl font-semibold">{item.title}</h3>
          <p className="text-[17px] leading-relaxed text-foreground/75">{item.text}</p>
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
            <p className="mt-1 pl-1 text-xs text-foreground/70">Source: Clinic information.pdf</p>
          </div>
        </div>
        <div className="flex items-center gap-2 rounded-full border border-border px-3 py-1.5">
          <span className="flex-1 text-sm text-foreground/70">Type a message</span>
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
          <span className="rounded-md border border-border px-2 py-0.5 text-xs text-foreground/70">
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
              <span className="shrink-0 text-xs text-foreground/70">{state}</span>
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
                <span className="block truncate text-foreground/75">{text}</span>
              </span>
              <span className="flex shrink-0 flex-col items-end gap-1 text-xs text-foreground/70">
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
          className="flex min-w-0 flex-col gap-5 rounded-3xl border border-border bg-background p-5 shadow-sm sm:last:col-span-2 lg:last:col-span-1"
        >
          <div className="overflow-hidden rounded-2xl border border-border bg-muted/30">
            <FeaturePreview title={item.title} />
          </div>
          <div>
            <StatusBadge status={item.status} />
            <h3 className="mt-3 text-2xl font-bold tracking-tight">{item.title}</h3>
            <p className="mt-2 text-[17px] leading-relaxed text-foreground/80">{item.text}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}

function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="grid gap-4 md:grid-cols-3">
      {steps.map((step, index) => (
        <li
          key={step.title}
          className="relative flex flex-col gap-4 rounded-xl border border-border bg-background p-6 shadow-sm"
        >
          <div className="flex items-center gap-3">
            <IconTile icon={stepIcon(index)} tone="muted" />
            <span className="text-sm font-semibold uppercase tracking-wide text-foreground/75">
              Step {index + 1}
            </span>
          </div>
          <h3 className="text-xl font-semibold">{step.title}</h3>
          <p className="text-[17px] leading-relaxed text-foreground/75">{step.text}</p>
        </li>
      ))}
    </ol>
  );
}

function UseCaseGrid({ items }: { items: UseCase[] }) {
  return (
    <ul className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => {
        return (
          <li
            key={item.industry}
            className="flex flex-col rounded-2xl border border-border bg-background p-6 shadow-sm md:last:col-span-2 lg:last:col-span-1"
          >
            <div className="flex flex-1 flex-col gap-3">
              <p className="text-sm font-semibold uppercase tracking-wide text-primary">
                {item.industry}
              </p>
              <h3 className="text-xl font-semibold leading-snug">{item.problem}</h3>
              <p className="text-[17px] leading-relaxed text-foreground/75">
                <span className="font-medium text-foreground">The assistant </span>
                {item.assistant}
              </p>
              <p className="text-[17px] leading-relaxed text-foreground/75">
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

function Faqs({ items }: { items: Faq[] }) {
  return (
    <div className="grid gap-3 md:grid-cols-2 md:items-start">
      {items.map((item) => (
        <details
          key={item.q}
          className="group rounded-2xl border border-border bg-background px-5 py-4"
        >
          <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-4 rounded-md text-lg font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
            {item.q}
            <span
              aria-hidden="true"
              className="text-2xl leading-none text-foreground/75 transition-transform group-open:rotate-45"
            >
              +
            </span>
          </summary>
          <p className="mt-3 text-[17px] leading-relaxed text-foreground/75">{item.a}</p>
        </details>
      ))}
    </div>
  );
}

/** Today vs roadmap, one row per capability, with an honest status on each. */
export function ProductFamily({ id = "roadmap", dark = false }: { id?: string; dark?: boolean }) {
  const muted = dark ? "text-background/75" : "text-foreground/75";
  const box = dark ? "border-background/15 bg-background/5" : "border-border bg-background";
  const groups: { title: string; note: string; items: typeof PORTFOLIO }[] = [
    {
      title: "Available today",
      note: "The website chat assistant, in free beta. This is the product you can sign up for.",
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
      className={`scroll-mt-20 ${SECTION_Y} ${dark ? "bg-foreground text-background" : ""}`}
      aria-labelledby={`${id}-heading`}
    >
      <div className={CONTAINER}>
        <div className="max-w-2xl">
          <Eyebrow dark={dark}>Roadmap</Eyebrow>
          <h2
            id={`${id}-heading`}
            className="mt-3 text-3xl font-bold tracking-tight text-balance md:text-4xl"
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
                    className={`flex items-start gap-3 rounded-2xl border p-4 ${box}`}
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

function CtaBand({ title, text, primary }: { title: string; text: string; primary: SiteLink }) {
  return (
    <section className="py-12 md:py-16">
      <div className={CONTAINER}>
        <div className="relative isolate overflow-hidden rounded-3xl bg-foreground p-8 text-background md:p-12">
          <div
            aria-hidden="true"
            className="absolute inset-0 -z-10 bg-[radial-gradient(50%_90%_at_92%_10%,color-mix(in_oklch,var(--primary)_40%,transparent),transparent_70%)]"
          />
          <div className="flex flex-col items-start justify-between gap-8 lg:flex-row lg:items-center">
            <div className="max-w-2xl">
              <h2 className="text-3xl font-bold tracking-tight text-balance md:text-4xl">
                {title}
              </h2>
              <p className="mt-3 text-lg leading-relaxed text-background/80">{text}</p>
            </div>
            <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
              <Button asChild size="lg" className="h-12 px-6 text-base">
                <Link to={primary.to}>
                  {primary.label}
                  <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
              <SecondaryLink link={SECONDARY_CTA} dark />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

/** The team view of the same booking conversation shown in the hero: the thread and the captured lead. Example data only. */
function InboxPreview() {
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
      className="overflow-hidden rounded-2xl border border-border bg-background shadow-xl"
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
              <div className="mt-1 flex items-center justify-between text-xs text-foreground/70">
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
              <dt className="text-foreground/70">Name</dt>
              <dd className="font-medium text-foreground">Visitor A</dd>
            </div>
            <div>
              <dt className="text-foreground/70">Phone</dt>
              <dd className="font-medium text-foreground">555 0100</dd>
            </div>
            <div>
              <dt className="text-foreground/70">Preferred time</dt>
              <dd className="font-medium text-foreground">Saturday morning</dd>
            </div>
            <div>
              <dt className="text-foreground/70">Status</dt>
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

function Showcase() {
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
              className="flex flex-col gap-3 rounded-2xl border border-border bg-background p-6 shadow-sm"
            >
              <span className="flex size-11 items-center justify-center rounded-xl bg-primary/10 text-primary ring-1 ring-inset ring-primary/15">
                <item.icon className="size-5" aria-hidden="true" />
              </span>
              <h3 className="text-lg font-semibold">{item.title}</h3>
              <p className="text-base leading-relaxed text-foreground/75">{item.text}</p>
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
      <ProductFamily dark />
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

function ProductTemplate({ page }: { page: ProductPage }) {
  return (
    <>
      <Hero
        eyebrow={page.eyebrow}
        title={page.hero.title}
        lead={page.hero.lead}
        primary={page.hero.primary}
        secondary={page.hero.secondary}
        visual={
          solutionImage(page.path) ? (
            <figure className="overflow-hidden rounded-3xl border border-background/15 shadow-2xl">
              <img
                src={solutionImage(page.path)}
                alt="Illustrative image for this use case"
                width={1024}
                height={768}
                loading="eager"
                decoding="async"
                className="block aspect-[4/3] h-auto w-full object-cover"
              />
            </figure>
          ) : (
            <ChatDemo />
          )
        }
      />
      {page.showcase && <Showcase />}
      <Section title="The problem it solves">
        <p className="max-w-3xl text-xl leading-relaxed">{page.problem}</p>
        <ul className="mt-6 grid gap-4 md:grid-cols-3">
          {page.outcomes.map((item) => (
            <li key={item} className="flex items-start gap-3 rounded-xl border border-border p-5">
              <Check className="mt-1 size-5 shrink-0 text-primary" aria-hidden="true" />
              <span className="text-[17px]">{item}</span>
            </li>
          ))}
        </ul>
      </Section>
      {page.capabilities.length > 0 && (
        <Section title="Features" muted>
          <CapabilityGrid items={page.capabilities} />
        </Section>
      )}
      {page.useCases.length > 0 && (
        <Section
          title="Where it helps"
          lead="Illustrative examples, not real customers or results."
        >
          <UseCaseGrid items={page.useCases} />
        </Section>
      )}
      {page.steps.length > 0 && (
        <Section title="Getting started">
          <Steps steps={page.steps} />
        </Section>
      )}
      {page.faqs.length > 0 && (
        <Section title="Questions" muted>
          <div className="max-w-3xl">
            <Faqs items={page.faqs} />
          </div>
        </Section>
      )}
      <CtaBand title={page.cta.title} text={page.cta.text} primary={page.cta.primary} />
    </>
  );
}

function PricingTemplate({ page }: { page: PricingPage }) {
  return (
    <>
      <section className="relative isolate overflow-hidden bg-foreground text-background">
        <div
          aria-hidden="true"
          className="absolute inset-0 -z-10 bg-[radial-gradient(50%_80%_at_90%_0%,color-mix(in_oklch,var(--primary)_36%,transparent),transparent_70%)]"
        />
        <div className={`${CONTAINER} py-14 md:py-20`}>
          <div className="max-w-3xl">
            <Eyebrow dark>{page.eyebrow}</Eyebrow>
            <h1 className="mt-4 text-4xl font-bold tracking-tight text-balance md:text-5xl">
              Free during the beta. Pricing announced later.
            </h1>
            <p className="mt-5 text-lg leading-relaxed text-background/80 md:text-xl">
              {page.lead}
            </p>
          </div>
        </div>
      </section>
      <section className={SECTION_Y}>
        <div className={`${CONTAINER} grid items-start gap-6 lg:grid-cols-12`}>
          <div className="grid gap-4 lg:col-span-7">
            {page.plans.map((plan) => (
              <article
                key={plan.name}
                className="rounded-3xl border-2 border-primary/50 bg-background p-6 shadow-lg md:p-8"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-4">
                  <h2 className="text-2xl font-semibold">{plan.name}</h2>
                  <p className="text-4xl font-bold tracking-tight">{plan.price}</p>
                </div>
                <p className="mt-2 text-[17px] leading-relaxed text-foreground/75">
                  {plan.summary}
                </p>
                <ul className="mt-6 grid gap-3 sm:grid-cols-2">
                  {plan.items.map((item) => (
                    <li key={item} className="flex items-start gap-3 text-[17px]">
                      <Check className="mt-1 size-5 shrink-0 text-primary" aria-hidden="true" />
                      {item}
                    </li>
                  ))}
                </ul>
                <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
                  <PrimaryLink link={plan.cta} />
                  <SecondaryLink link={SECONDARY_CTA} />
                </div>
                <p className="mt-4 text-base text-foreground/70">
                  No card, no payment details, nothing charged during the beta.
                </p>
              </article>
            ))}
            <ul className="grid gap-2.5 rounded-2xl border border-border bg-muted/40 p-6 text-[17px] leading-relaxed text-foreground/85">
              {page.notes.map((note) => (
                <li key={note} className="flex items-start gap-3">
                  <CircleCheck className="mt-1 size-5 shrink-0 text-primary" aria-hidden="true" />
                  {note}
                </li>
              ))}
            </ul>
          </div>
          <aside className="rounded-3xl border border-border bg-background p-6 shadow-sm md:p-8 lg:col-span-5">
            <h2 className="text-2xl font-semibold">Talk to the founder</h2>
            <p className="mt-3 text-[17px] leading-relaxed text-foreground/75">
              Pricing is not final, so there is no price list to hide behind. Email us about your
              business and you will get a straight answer on what is free today, what is planned,
              and what paid plans are likely to cover.
            </p>
            <p className="mt-5">
              <a
                href={`mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent("OraOne pricing question")}`}
                className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-primary px-5 py-2.5 font-semibold text-primary-foreground hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                Email {CONTACT_EMAIL}
              </a>
            </p>
            <p className="mt-4 text-base text-foreground/70">
              Already have an account? Use Sign in at the top of the page.
            </p>
          </aside>
        </div>
      </section>
      <Section eyebrow="FAQ" title="Pricing questions" muted>
        <div className="max-w-3xl">
          <Faqs items={page.faqs} />
        </div>
      </Section>
    </>
  );
}

function DocsTemplate({ page }: { page: DocsPage }) {
  return (
    <div
      className={`${CONTAINER} grid grid-cols-1 gap-10 py-12 lg:grid-cols-[14rem_minmax(0,1fr)] lg:py-16`}
    >
      <aside aria-label="Documentation" className="min-w-0 lg:sticky lg:top-24 lg:self-start">
        <nav className="grid grid-cols-2 gap-x-4 gap-y-5 md:grid-cols-4 lg:grid-cols-1 lg:gap-6">
          {DOCS_TREE.map((group) => (
            <div key={group.group}>
              <p className="text-sm font-semibold uppercase tracking-wide text-foreground/75">
                {group.group}
              </p>
              <ul className="mt-2 grid gap-1">
                {group.links.map((item) => (
                  <li key={item.to}>
                    <Link
                      to={item.to}
                      activeOptions={{ exact: true }}
                      aria-current={item.to === page.path ? "page" : undefined}
                      className={`block rounded-lg px-3 py-2 text-base md:text-[15px] ${item.to === page.path ? "bg-accent font-semibold text-accent-foreground" : "hover:bg-muted"}`}
                    >
                      {item.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
      </aside>
      <article className="min-w-0 max-w-3xl">
        <p className="text-sm font-semibold uppercase tracking-wide text-primary">{page.group}</p>
        <h1 className="mt-3 text-4xl font-bold tracking-tight md:text-5xl">
          {page.title.split(" | ")[0]}
        </h1>
        <p
          role="note"
          className="mt-6 rounded-xl border border-border bg-muted/50 p-4 text-[16px] text-foreground/85"
        >
          Documentation status: AI Chat is in free beta. These guides describe the intended setup.
          Steps are not yet verified for production use.
        </p>
        <p className="mt-4 text-xl leading-relaxed text-foreground/75">{page.lead}</p>
        <div className="mt-10 grid gap-10">
          {page.sections.map((section, index) => (
            <section key={section.heading} aria-labelledby={`sec-${index}`} className="min-w-0">
              <h2 id={`sec-${index}`} className="text-2xl font-semibold">
                {section.heading}
              </h2>
              {section.body.map((p) => (
                <p key={p} className="mt-3 text-[17px] leading-relaxed">
                  {p}
                </p>
              ))}
              {section.list && (
                <ul className="mt-4 grid min-w-0 gap-2">
                  {section.list.map((item) => (
                    <li key={item} className="min-w-0">
                      <code className="block overflow-x-auto whitespace-pre rounded-lg bg-foreground px-4 py-3 text-base leading-relaxed text-background md:text-[15px]">
                        {item}
                      </code>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}
        </div>
        {page.checkpoint && (
          <aside className="mt-10 flex gap-4 rounded-2xl border border-primary/30 bg-primary/5 p-6 text-foreground">
            <CircleCheck className="mt-1 size-6 shrink-0" aria-hidden="true" />
            <div>
              <p className="text-lg font-semibold">Check it works</p>
              <p className="mt-1 text-[17px]">{page.checkpoint}</p>
            </div>
          </aside>
        )}
        {page.next && (
          <div className="mt-10 border-t border-border pt-8">
            <p className="text-sm text-foreground/75">Next</p>
            <Link
              to={page.next.to}
              className="mt-2 inline-flex items-center gap-2 text-xl font-semibold text-primary hover:underline"
            >
              {page.next.label}
              <ArrowRight aria-hidden="true" />
            </Link>
          </div>
        )}
      </article>
    </div>
  );
}

function ArticleTemplate({ page }: { page: ArticlePage }) {
  return (
    <>
      <div className="border-b border-border bg-muted/40">
        <div className={`${CONTAINER} py-12 md:py-16`}>
          <div className="max-w-3xl">
            <Eyebrow>{page.eyebrow}</Eyebrow>
            <h1 className="mt-4 text-4xl font-bold tracking-tight md:text-5xl">
              {page.title.split(" | ")[0]}
            </h1>
            <p className="mt-5 text-xl leading-relaxed text-foreground/80">{page.lead}</p>
            <p className="mt-4 text-sm text-foreground/75">
              {page.draft ? "Draft. Last revised " : "Page last reviewed "}
              {page.updated}
            </p>
          </div>
        </div>
      </div>
      <div className={`${CONTAINER} grid gap-12 py-12 md:py-16 lg:grid-cols-12`}>
        <div className="lg:col-span-8">
          {page.draft && (
            <div
              role="note"
              className="mb-10 rounded-2xl border-2 border-primary/50 bg-primary/5 p-5 text-[16px] leading-relaxed"
            >
              <p className="font-semibold">Draft — pending approval.</p>
              <p className="mt-1 text-foreground/85">
                This page is a working draft. It has not been legally reviewed or approved, and it
                is not final terms. Questions about it:{" "}
                <a
                  className="font-medium underline underline-offset-4"
                  href={`mailto:${CONTACT_EMAIL}`}
                >
                  {CONTACT_EMAIL}
                </a>
                .
              </p>
            </div>
          )}
          {page.pullquote && (
            <p className="mb-12 border-l-4 border-primary pl-6 text-xl font-semibold leading-snug tracking-tight text-foreground md:text-3xl">
              {page.pullquote}
            </p>
          )}
          <div className="grid gap-12">
            {page.sections.map((section) => (
              <section key={section.heading}>
                <h2 className="text-2xl font-semibold">{section.heading}</h2>
                {section.body.map((p) => (
                  <p key={p} className="mt-3 text-[17px] leading-relaxed text-foreground/85">
                    {p}
                  </p>
                ))}
                {section.list && (
                  <ul className="mt-4 grid list-disc gap-2 pl-6 text-[17px] leading-relaxed">
                    {section.list.map((item) => (
                      <li key={item} className="min-w-0">
                        {item}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
          </div>
        </div>
        <aside className="lg:col-span-4">
          <div className="grid gap-6 rounded-2xl border border-border bg-background p-6 lg:sticky lg:top-24">
            {page.draft ? (
              <div>
                <p className="text-xl font-semibold text-foreground">Questions about this draft</p>
                <p className="mt-2 text-[16px] leading-relaxed text-foreground/85">
                  Email{" "}
                  <a
                    className="font-medium underline underline-offset-4"
                    href={`mailto:${CONTACT_EMAIL}`}
                  >
                    {CONTACT_EMAIL}
                  </a>{" "}
                  for general questions, or{" "}
                  <a
                    className="font-medium underline underline-offset-4"
                    href={`mailto:${PRIVACY_EMAIL}`}
                  >
                    {PRIVACY_EMAIL}
                  </a>{" "}
                  for privacy questions.
                </p>
              </div>
            ) : (
              <div>
                <p className="text-xl font-semibold text-foreground">See what works today</p>
                <p className="mt-2 text-[16px] leading-relaxed text-foreground/85">
                  The website chat assistant is in free beta. Sign up with your own documents, or
                  view the sample demo first — it uses example data only.
                </p>
                <div className="mt-4 flex flex-col gap-3">
                  <PrimaryLink link={PRIMARY_CTA} />
                  <SecondaryLink link={SECONDARY_CTA} />
                </div>
              </div>
            )}
          </div>
        </aside>
      </div>
    </>
  );
}

const GROUP_NOTE: Partial<Record<Status, string>> = {
  available: "Working today in the free beta.",
  active: "The product you can sign up for today.",
  "in-development": "Being built now. Not live yet.",
  planned: "On the roadmap. Needs setup and testing; no dates promised.",
  vision: "Longer-term direction, not a commitment.",
};

function ListTemplate({ page }: { page: ListPage }) {
  const groups: Status[] = ["available", "active", "in-development", "planned", "vision"];
  return (
    <>
      <div className={`${CONTAINER} py-12 md:py-16`}>
        <div className="max-w-3xl">
          <Eyebrow>{page.eyebrow}</Eyebrow>
          <h1 className="mt-4 text-4xl font-bold tracking-tight text-balance md:text-5xl">
            {page.title.split(" | ")[0]}
          </h1>
          <p className="mt-5 text-xl leading-relaxed text-foreground/75">{page.lead}</p>
          <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <PrimaryLink link={PRIMARY_CTA} />
            <SecondaryLink link={SECONDARY_CTA} />
          </div>
        </div>
        <div className="mt-12 grid gap-12">
          {groups.map((status) => {
            const items = page.items.filter((item) => item.status === status);
            if (items.length === 0) return null;
            return (
              <section key={status} aria-labelledby={`g-${status}`}>
                <h2 id={`g-${status}`} className="flex flex-wrap items-center gap-3">
                  <StatusBadge status={status} />
                  <span className="text-base font-normal text-foreground/70">
                    {GROUP_NOTE[status]}
                  </span>
                </h2>
                <ul className="mt-4 divide-y divide-border rounded-2xl border border-border bg-background shadow-sm">
                  {items.map((item) => (
                    <li
                      key={item.id}
                      className="grid gap-1.5 p-5 md:grid-cols-[16rem_1fr] md:gap-6 md:p-6"
                    >
                      <span className="flex items-start gap-3 text-lg font-semibold">
                        <IconTile icon={capabilityIcon(item.title)} tone="muted" />
                        <span className="pt-2">{item.title}</span>
                      </span>
                      <span className="text-[17px] leading-relaxed text-foreground/75 md:pt-2">
                        {item.text}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
      </div>
      <CtaBand
        title="Start with what works today"
        text="Sign up free, add your documents and test the answers. The sample demo shows the same flow with example data."
        primary={PRIMARY_CTA}
      />
    </>
  );
}

function HubTemplate({ page }: { page: HubPage }) {
  return (
    <>
      <section className={SECTION_Y}>
        <div className={CONTAINER}>
          <div className="max-w-3xl">
            <Eyebrow>{page.eyebrow}</Eyebrow>
            <h1 className="mt-4 text-4xl font-bold tracking-tight md:text-5xl">
              {page.title.split(" | ")[0]}
            </h1>
            <p className="mt-4 text-xl leading-relaxed text-foreground/75">{page.lead}</p>
            {page.path.startsWith("/docs") && (
              <p
                role="note"
                className="mt-6 rounded-xl border border-border bg-muted/50 p-4 text-[16px] text-foreground/85"
              >
                Documentation status: AI Chat is in active development. These guides describe the
                intended setup. Steps are not yet verified for production use.
              </p>
            )}
          </div>
          <ul className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {page.cards.map((card) => (
              <li key={card.to + card.title}>
                <Link
                  to={card.to}
                  className="group flex h-full flex-col overflow-hidden rounded-2xl border border-border bg-background shadow-sm transition-shadow hover:shadow-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  {solutionImage(card.to) && (
                    <span className="block aspect-[4/3] overflow-hidden bg-muted">
                      <img
                        src={solutionImage(card.to)}
                        alt=""
                        aria-hidden="true"
                        width={1024}
                        height={768}
                        loading="lazy"
                        decoding="async"
                        className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"
                      />
                    </span>
                  )}
                  <span className="flex flex-1 flex-col gap-3 p-6">
                    {card.status && <StatusBadge status={card.status} />}
                    <span className="text-xl font-semibold">{card.title}</span>
                    <span className="text-[17px] leading-relaxed text-foreground/75">
                      {card.text}
                    </span>
                    <span className="mt-auto inline-flex items-center gap-2 pt-2 font-medium text-primary">
                      Open
                      <ArrowRight
                        className="size-4 transition-transform group-hover:translate-x-1"
                        aria-hidden="true"
                      />
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </section>
      {page.path === "/products" && <ProductFamily id="family" />}
    </>
  );
}

function FormTemplate({ page }: { page: FormPage }) {
  const [opened, setOpened] = useState(false);
  const label: Record<FormPage["fields"][number], string> = {
    name: "Full name",
    email: "Work email",
    company: "Company (optional)",
    message: page.messageLabel,
  };
  const mailboxes = [
    { label: "General and pricing", email: CONTACT_EMAIL },
    { label: "Support", email: SUPPORT_EMAIL },
    { label: "Privacy", email: PRIVACY_EMAIL },
    { label: "Security", email: SECURITY_EMAIL },
  ];
  return (
    <>
      <div className={`${CONTAINER} grid gap-12 py-12 md:py-16 lg:grid-cols-12`}>
        <div className="min-w-0 lg:col-span-5">
          <Eyebrow>{page.eyebrow}</Eyebrow>
          <h1 className="mt-4 text-4xl font-bold tracking-tight text-balance md:text-5xl">
            {page.title.split(" | ")[0]}
          </h1>
          <p className="mt-5 text-xl leading-relaxed text-foreground/75">{page.lead}</p>
          <p
            role="note"
            className="mt-6 rounded-2xl border border-primary/30 bg-primary/5 p-4 text-[16px] leading-relaxed"
          >
            {page.notice}
          </p>
          {page.sample ? (
            <div className="mt-8 grid gap-3">
              <PrimaryLink link={PRIMARY_CTA} />
              <p className="text-base leading-relaxed text-foreground/70">
                Or open the sample workspace to click through the inbox and leads with example data.
                It is not a live account and holds no real customer information.
              </p>
              <p>
                <Link
                  to="/app"
                  className="inline-flex min-h-11 items-center gap-2 font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  Open sample workspace (example data)
                  <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
              </p>
            </div>
          ) : (
            <div className="mt-8">
              <h2 className="text-lg font-semibold">Email us directly</h2>
              <ul className="mt-3 grid gap-2">
                {mailboxes.map((box) => (
                  <li key={box.email} className="flex flex-wrap gap-x-3 text-[17px]">
                    <span className="text-foreground/70">{box.label}:</span>
                    <a
                      href={`mailto:${box.email}`}
                      className="font-medium underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      {box.email}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        <form
          className="grid min-w-0 gap-5 self-start rounded-3xl border border-border bg-background p-6 shadow-sm md:p-8 lg:col-span-6 lg:col-start-7"
          onSubmit={(event) => {
            // No form backend: compose a real email in the visitor's mail app instead of
            // pretending a message was sent.
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const lines = [
              `Name: ${String(data.get("name") ?? "")}`,
              `Email: ${String(data.get("email") ?? "")}`,
              `Company: ${String(data.get("company") ?? "")}`,
              "",
              String(data.get("message") ?? ""),
            ];
            window.location.href = `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(
              page.emailSubject,
            )}&body=${encodeURIComponent(lines.join("\n"))}`;
            setOpened(true);
          }}
        >
          {page.fields.map((field) => {
            const id = `field-${field}`;
            const required = field !== "company";
            const common = {
              id,
              name: field,
              required,
              autoComplete:
                field === "name"
                  ? "name"
                  : field === "email"
                    ? "email"
                    : field === "company"
                      ? "organization"
                      : undefined,
              className:
                "min-w-0 rounded-xl border border-input bg-background px-4 py-3 text-[17px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
            };
            return (
              <div key={field} className="grid gap-2">
                <label htmlFor={id} className="text-[16px] font-medium">
                  {label[field]}
                  {required && <span className="text-foreground/70"> (required)</span>}
                </label>
                {field === "message" ? (
                  <textarea {...common} rows={5} />
                ) : (
                  <input {...common} type={field === "email" ? "email" : "text"} />
                )}
              </div>
            );
          })}
          <Button type="submit" size="lg" className="h-12 justify-self-start px-6 text-base">
            {page.submitLabel}
            <ArrowRight aria-hidden="true" />
          </Button>
          {opened && (
            <p role="status" className="rounded-xl bg-muted p-4 text-[16px] leading-relaxed">
              Your email app should now show a draft addressed to {CONTACT_EMAIL}. Nothing has been
              sent yet — press send in your email app to reach us. If nothing opened, email{" "}
              {CONTACT_EMAIL} directly.
            </p>
          )}
        </form>
      </div>
      {page.sample && (
        <Section
          eyebrow="Sample data"
          title="What the sample shows"
          lead="An example clinic conversation and the lead it captures, exactly as your team would see them in the inbox. Names, numbers and times are made up for the sample."
          muted
        >
          <div className="grid items-start gap-6 lg:grid-cols-2">
            <ChatDemo />
            <InboxPreview />
          </div>
        </Section>
      )}
    </>
  );
}

/** Renders any public page from its content record. */
export function SiteTemplate({ page }: { page: SitePage }) {
  let body: ReactNode;
  switch (page.kind) {
    case "landing":
      body = <LandingTemplate page={page} />;
      break;
    case "product":
      body = <ProductTemplate page={page} />;
      break;
    case "pricing":
      body = <PricingTemplate page={page} />;
      break;
    case "docs":
      body = <DocsTemplate page={page} />;
      break;
    case "article":
      body = <ArticleTemplate page={page} />;
      break;
    case "list":
      body = <ListTemplate page={page} />;
      break;
    case "hub":
      body = <HubTemplate page={page} />;
      break;
    case "form":
      body = <FormTemplate page={page} />;
      break;
  }
  return <SiteLayout>{body}</SiteLayout>;
}
