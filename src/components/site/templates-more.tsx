import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowRight, Check, CircleCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTurnstile } from "@/components/oraone/use-turnstile";
import { submitContact } from "@/lib/api/contact";
import { messageOf } from "@/lib/api/client";
import { DOCS_TREE } from "@/content/site/navigation";
import type {
  ArticlePage,
  DocsPage,
  FormPage,
  HubPage,
  ListPage,
  PricingPage,
  ProductPage,
  SitePage,
  Status,
} from "@/content/site/types";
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
import { capabilityIcon } from "./icons";
import { IconTile } from "./IconTile";
import { solutionImage } from "./images";
import {
  CapabilityGrid,
  ChatDemo,
  CtaBand,
  Eyebrow,
  Faqs,
  Hero,
  InboxPreview,
  PrimaryLink,
  ProductFamily,
  SecondaryLink,
  Section,
  Showcase,
  StatusBadge,
  Steps,
  UseCaseGrid,
} from "./templates";

// Non-landing page templates, split from templates.tsx so the home page does
// not download pricing/docs/article/form code it never renders. Loaded lazily
// by SiteTemplate for every other page kind; shared sections stay in
// templates.tsx and are imported from there.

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
            <figure className="overflow-hidden rounded-xl border border-border shadow-[0_20px_50px_-24px_rgb(10_14_26/0.25)]">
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
        <p className="max-w-3xl text-lg leading-relaxed text-muted-foreground">{page.problem}</p>
        <ul className="mt-6 grid gap-4 md:grid-cols-3">
          {page.outcomes.map((item) => (
            <li
              key={item}
              className="flex items-start gap-3 rounded-xl border border-border bg-background p-5"
            >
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
      <section className="border-b border-border bg-background">
        <div className={`${CONTAINER} py-12 md:py-16`}>
          <div className="max-w-3xl">
            <Eyebrow>{page.eyebrow}</Eyebrow>
            <h1 className="mt-5 text-[40px] font-semibold leading-[1.08] tracking-[-0.03em] text-balance md:text-[46px]">
              Free during the beta. Pricing announced later.
            </h1>
            <p className="mt-6 text-lg leading-relaxed text-muted-foreground md:text-xl">
              {page.lead}
            </p>
          </div>
        </div>
      </section>
      <section className="py-10 md:py-14">
        <div className={`${CONTAINER} grid items-start gap-6 lg:grid-cols-12`}>
          <div className="grid gap-4 lg:col-span-7">
            {page.plans.map((plan) => (
              <article
                key={plan.name}
                className="rounded-xl border border-primary/30 bg-background p-6 shadow-[0_1px_2px_rgb(10_14_26/0.04),0_12px_32px_-16px_rgb(10_14_26/0.12)] md:p-8"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-4">
                  <h2 className="text-xl font-semibold tracking-tight">{plan.name}</h2>
                  <p className="text-[34px] font-semibold leading-none tracking-[-0.03em]">
                    {plan.price}
                  </p>
                </div>
                <p className="mt-2 text-[17px] leading-relaxed text-muted-foreground">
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
                <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
                  No card, no payment details, nothing charged during the beta, and no paid
                  checkout. Access is by request — we reply by email.
                </p>
              </article>
            ))}
            <ul className="grid gap-2.5 rounded-xl border border-border bg-muted/30 p-6 text-base leading-relaxed text-foreground/85">
              {page.notes.map((note) => (
                <li key={note} className="flex items-start gap-3">
                  <CircleCheck className="mt-1 size-5 shrink-0 text-primary" aria-hidden="true" />
                  {note}
                </li>
              ))}
            </ul>
          </div>
          <aside className="rounded-xl border border-border bg-background p-6 md:p-8 lg:col-span-5">
            <h2 className="text-xl font-semibold tracking-tight">Request access</h2>
            <p className="mt-3 text-[17px] leading-relaxed text-muted-foreground">
              Paid plans are not yet available, so there is no price list to hide behind. Request
              free beta access and tell us about your business — you will get a straight answer on
              what is free today and what is still planned.
            </p>
            <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
              <PrimaryLink link={PRIMARY_CTA} />
              <a
                href={`mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent("OraOne beta access request")}`}
                className="inline-flex min-h-11 items-center gap-2 break-all rounded-lg border border-border px-5 py-2.5 text-[15px] font-medium hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                Email {CONTACT_EMAIL}
              </a>
            </div>
            <p className="mt-4 text-base text-muted-foreground">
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
      className={`${CONTAINER} grid grid-cols-1 gap-10 py-12 lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-16 lg:py-16`}
    >
      <aside aria-label="Documentation" className="min-w-0 lg:sticky lg:top-24 lg:self-start">
        <nav className="grid grid-cols-2 gap-x-4 gap-y-5 md:grid-cols-4 lg:grid-cols-1 lg:gap-6">
          {DOCS_TREE.map((group) => (
            <div key={group.group}>
              <p className="px-2.5 text-xs font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                {group.group}
              </p>
              <ul className="mt-2 grid gap-1">
                {group.links.map((item) => (
                  <li key={item.to}>
                    <Link
                      to={item.to}
                      activeOptions={{ exact: true }}
                      aria-current={item.to === page.path ? "page" : undefined}
                      className={`block rounded-md px-2.5 py-1.5 text-[15px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${item.to === page.path ? "bg-primary/10 font-medium text-primary" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"}`}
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
      <article className="min-w-0 max-w-[44rem]">
        <Eyebrow>{page.group}</Eyebrow>
        <h1 className="mt-4 text-4xl font-semibold leading-[1.1] tracking-[-0.025em] md:text-[44px]">
          {page.title.split(" | ")[0]}
        </h1>
        <p
          role="note"
          className="mt-6 rounded-lg border border-border bg-muted/40 p-4 text-sm leading-relaxed text-foreground/85"
        >
          Documentation status: AI Chat is in free beta. These guides describe the intended setup.
          Steps are not yet verified for production use.
        </p>
        <p className="mt-5 text-lg leading-relaxed text-muted-foreground">{page.lead}</p>
        <div className="mt-10 grid gap-10">
          {page.sections.map((section, index) => (
            <section key={section.heading} aria-labelledby={`sec-${index}`} className="min-w-0">
              <h2 id={`sec-${index}`} className="text-[22px] font-semibold tracking-tight">
                {section.heading}
              </h2>
              {section.body.map((p) => (
                <p key={p} className="mt-3 text-base leading-7 text-foreground/85">
                  {p}
                </p>
              ))}
              {section.list && (
                <ul className="mt-4 grid min-w-0 gap-2">
                  {section.list.map((item) => (
                    <li key={item} className="min-w-0">
                      <code className="block overflow-x-auto whitespace-pre rounded-lg border border-border bg-muted/50 px-4 py-3 font-mono text-[13.5px] leading-relaxed text-foreground">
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
          <aside className="mt-10 flex gap-4 rounded-xl border border-primary/20 bg-primary/[0.04] p-6 text-foreground">
            <CircleCheck className="mt-1 size-6 shrink-0 text-primary" aria-hidden="true" />
            <div>
              <p className="text-lg font-semibold">Check it works</p>
              <p className="mt-1 text-[17px]">{page.checkpoint}</p>
            </div>
          </aside>
        )}
        {page.next && (
          <div className="mt-12 border-t border-border pt-8">
            <Link
              to={page.next.to}
              className="group flex items-center justify-between gap-4 rounded-xl border border-border bg-background p-5 transition-colors hover:border-primary/30 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <span>
                <span className="block text-sm text-muted-foreground">Next</span>
                <span className="mt-1 block text-lg font-semibold tracking-tight">
                  {page.next.label}
                </span>
              </span>
              <ArrowRight
                className="size-5 shrink-0 text-primary transition-transform group-hover:translate-x-0.5"
                aria-hidden="true"
              />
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
      <div className="border-b border-border bg-background">
        <div className={`${CONTAINER} py-14 md:py-20`}>
          <div className="max-w-3xl">
            <Eyebrow>{page.eyebrow}</Eyebrow>
            <h1 className="mt-5 text-4xl font-semibold leading-[1.1] tracking-[-0.025em] text-balance md:text-[44px]">
              {page.title.split(" | ")[0]}
            </h1>
            <p className="mt-5 text-lg leading-relaxed text-muted-foreground">{page.lead}</p>
            <p className="mt-4 text-sm text-muted-foreground">
              {page.draft ? "Draft. Last revised " : "Page last reviewed "}
              {page.updated}
            </p>
          </div>
        </div>
      </div>
      <div className={`${CONTAINER} grid gap-12 py-14 md:py-20 lg:grid-cols-12`}>
        <div className="min-w-0 max-w-[42rem] lg:col-span-8">
          {page.draft && (
            <div
              role="note"
              className="mb-10 rounded-xl border border-primary/25 bg-primary/[0.04] p-5 text-[15px] leading-relaxed"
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
            <p className="mb-12 border-l-2 border-primary pl-6 text-2xl font-semibold leading-snug tracking-[-0.02em] text-foreground">
              {page.pullquote}
            </p>
          )}
          <div className="grid gap-10">
            {page.sections.map((section) => (
              <section key={section.heading}>
                <h2 className="text-xl font-semibold tracking-tight">{section.heading}</h2>
                {section.body.map((p) => (
                  <p key={p} className="mt-3 text-base leading-7 text-foreground/85">
                    {p}
                  </p>
                ))}
                {section.list && (
                  <ul className="mt-4 grid list-disc gap-2 pl-6 text-base leading-7 text-foreground/85 marker:text-primary">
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
          <div className="grid gap-6 rounded-xl border border-border bg-background p-6 lg:sticky lg:top-24">
            {page.draft ? (
              <div>
                <p className="text-lg font-semibold tracking-tight text-foreground">
                  Questions about this draft
                </p>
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
                <p className="text-lg font-semibold tracking-tight text-foreground">
                  See what works today
                </p>
                <p className="mt-2 text-[16px] leading-relaxed text-foreground/85">
                  The website chat assistant is in free beta. Sign-up is closed until legal
                  approval, so request access — or view the sample demo first, which uses example
                  data only.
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
  available: "Built and in free beta. Sign-up is closed until legal approval.",
  active: "In free beta today. Sign-up is closed until legal approval.",
  "in-development": "Being built now. Not live yet.",
  planned: "On the roadmap. Needs setup and testing; no dates promised.",
  vision: "Longer-term direction, not a commitment.",
};

function ListTemplate({ page }: { page: ListPage }) {
  const groups: Status[] = ["available", "active", "in-development", "planned", "vision"];
  return (
    <>
      <div className={`${CONTAINER} py-14 md:py-20`}>
        <div className="max-w-3xl">
          <Eyebrow>{page.eyebrow}</Eyebrow>
          <h1 className="mt-5 text-[40px] font-semibold leading-[1.08] tracking-[-0.03em] text-balance md:text-[52px]">
            {page.title.split(" | ")[0]}
          </h1>
          <p className="mt-6 text-lg leading-relaxed text-muted-foreground md:text-xl">
            {page.lead}
          </p>
          <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <PrimaryLink link={PRIMARY_CTA} />
            <SecondaryLink link={SECONDARY_CTA} />
          </div>
        </div>
        <div className="mt-16 grid gap-14">
          {groups.map((status) => {
            const items = page.items.filter((item) => item.status === status);
            if (items.length === 0) return null;
            return (
              <section key={status} aria-labelledby={`g-${status}`}>
                <h2 id={`g-${status}`} className="flex flex-wrap items-center gap-3">
                  <StatusBadge status={status} />
                  <span className="text-base font-normal text-muted-foreground">
                    {GROUP_NOTE[status]}
                  </span>
                </h2>
                <ul className="mt-5 divide-y divide-border overflow-hidden rounded-xl border border-border bg-background">
                  {items.map((item) => (
                    <li
                      key={item.id}
                      className="grid gap-1.5 p-5 transition-colors hover:bg-muted/30 md:grid-cols-[16rem_1fr] md:gap-6 md:p-6"
                    >
                      <span className="flex items-start gap-3 text-base font-semibold tracking-tight">
                        <IconTile icon={capabilityIcon(item.title)} tone="muted" />
                        <span className="pt-2">{item.title}</span>
                      </span>
                      <span className="text-[15px] leading-relaxed text-muted-foreground md:pt-2">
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
        text="Request access to the free beta, or view the sample demo first — it shows the same flow with example data."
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
            <h1 className="mt-5 text-[40px] font-semibold leading-[1.08] tracking-[-0.03em] text-balance md:text-[52px]">
              {page.title.split(" | ")[0]}
            </h1>
            <p className="mt-5 text-lg leading-relaxed text-muted-foreground">{page.lead}</p>
            {page.path.startsWith("/docs") && (
              <p
                role="note"
                className="mt-6 rounded-lg border border-border bg-muted/40 p-4 text-sm leading-relaxed text-foreground/85"
              >
                Documentation status: AI Chat is in active development. These guides describe the
                intended setup. Steps are not yet verified for production use.
              </p>
            )}
          </div>
          <ul className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {page.cards.map((card) => (
              <li key={card.to + card.title}>
                <Link
                  to={card.to}
                  className="group flex h-full flex-col overflow-hidden rounded-xl border border-border bg-background transition-colors hover:border-primary/30 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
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
                    <span className="text-lg font-semibold tracking-tight">{card.title}</span>
                    <span className="text-[15px] leading-relaxed text-muted-foreground">
                      {card.text}
                    </span>
                    <span className="mt-auto inline-flex items-center gap-2 pt-2 text-sm font-medium text-primary">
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
  const [sending, setSending] = useState(false);
  const [sentTo, setSentTo] = useState("");
  const [formError, setFormError] = useState("");
  const turnstile = useTurnstile(page.submitType === "demo" ? "demo-request" : "contact");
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
      <div className={`${CONTAINER} grid gap-12 py-14 md:py-20 lg:grid-cols-12`}>
        <div className="min-w-0 lg:col-span-5">
          <Eyebrow>{page.eyebrow}</Eyebrow>
          <h1 className="mt-5 text-[40px] font-semibold leading-[1.08] tracking-[-0.03em] text-balance md:text-[52px]">
            {page.title.split(" | ")[0]}
          </h1>
          <p className="mt-6 text-lg leading-relaxed text-muted-foreground md:text-xl">
            {page.lead}
          </p>
          <p
            role="note"
            className="mt-6 rounded-xl border border-primary/20 bg-primary/[0.04] p-4 text-[15px] leading-relaxed"
          >
            {page.notice}
          </p>
          {page.sample ? (
            <div className="mt-8 grid gap-3">
              <PrimaryLink link={PRIMARY_CTA} />
              <p className="text-base leading-relaxed text-muted-foreground">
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
                  <li key={box.label} className="flex flex-wrap gap-x-3 text-[17px]">
                    <span className="text-muted-foreground">{box.label}:</span>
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
          className="grid min-w-0 gap-5 self-start rounded-2xl border border-border bg-background p-6 shadow-[0_20px_50px_-28px_rgb(10_14_26/0.25)] md:p-8 lg:col-span-6 lg:col-start-7"
          onSubmit={async (event) => {
            event.preventDefault();
            setFormError("");
            setSentTo("");
            if (turnstile.guardMessage) {
              setFormError(turnstile.guardMessage);
              return;
            }
            const form = event.currentTarget;
            const data = new FormData(form);
            const email = String(data.get("email") ?? "").trim();
            const message = String(data.get("message") ?? "").trim();
            setSending(true);
            try {
              await submitContact({
                name: String(data.get("name") ?? "").trim(),
                email,
                ...(String(data.get("company") ?? "").trim()
                  ? { company: String(data.get("company")).trim() }
                  : {}),
                message: page.path === "/help/contact" ? `Support request:\n\n${message}` : message,
                type: page.submitType,
                ...(turnstile.token ? { turnstile_token: turnstile.token } : {}),
              });
              form.reset();
              setSentTo(email);
              turnstile.reset();
            } catch (err) {
              turnstile.reset();
              setFormError(
                messageOf(
                  err,
                  "Your message couldn't be sent right now. Please try again, or email us directly.",
                ),
              );
            } finally {
              setSending(false);
            }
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
                "min-w-0 rounded-lg border border-input bg-background px-3.5 py-2.5 text-base placeholder:text-muted-foreground focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
            };
            return (
              <div key={field} className="grid gap-2">
                <label htmlFor={id} className="text-sm font-medium">
                  {label[field]}
                  {required && <span className="text-muted-foreground"> (required)</span>}
                </label>
                {field === "message" ? (
                  <textarea {...common} rows={5} />
                ) : (
                  <input {...common} type={field === "email" ? "email" : "text"} />
                )}
              </div>
            );
          })}
          {turnstile.element}
          {formError && (
            <p
              role="alert"
              className="rounded-lg border border-destructive/40 bg-destructive/5 p-4 text-[15px] leading-relaxed text-destructive"
            >
              {formError} You can also email{" "}
              <a
                href={`mailto:${CONTACT_EMAIL}`}
                className="font-medium underline underline-offset-4"
              >
                {CONTACT_EMAIL}
              </a>{" "}
              directly.
            </p>
          )}
          <Button
            type="submit"
            size="lg"
            disabled={sending}
            className="h-11 justify-self-start rounded-lg px-5 text-[15px] font-medium shadow-none"
          >
            {sending ? "Sending…" : page.submitLabel}
            <ArrowRight aria-hidden="true" />
          </Button>
          {sentTo && (
            <p
              role="status"
              className="rounded-lg border border-border bg-muted/40 p-4 text-[15px] leading-relaxed"
            >
              Message received. We will reply to {sentTo}. If you do not hear back, email{" "}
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

export function MoreTemplate({ page }: { page: Exclude<SitePage, { kind: "landing" }> }) {
  switch (page.kind) {
    case "product":
      return <ProductTemplate page={page} />;
    case "pricing":
      return <PricingTemplate page={page} />;
    case "docs":
      return <DocsTemplate page={page} />;
    case "article":
      return <ArticleTemplate page={page} />;
    case "list":
      return <ListTemplate page={page} />;
    case "hub":
      return <HubTemplate page={page} />;
    case "form":
      return <FormTemplate page={page} />;
  }
}
