import { Link } from "@tanstack/react-router";
import { ArrowRight, Check, CircleCheck, Clock } from "lucide-react";
import { DOCS_TREE } from "@/content/site/navigation";
import type { DocsPage, PricingPage, SitePage } from "@/content/site/types";
import { CONTAINER, CONTACT_EMAIL, PRIMARY_CTA, SECONDARY_CTA, TYPE } from "./layout";
import { Eyebrow } from "./templates-primitives";
import { Faqs } from "./templates-sections";
import { HubTemplate, ListTemplate, ProductTemplate } from "./templates-more-pages";
import { ArticleTemplate } from "./templates-more-article";
import { FormTemplate } from "./templates-more-form";
import { LANDING_PHOTOS } from "./images";

// Non-landing page templates, loaded lazily by SiteTemplate so the home page
// does not download pricing/docs/article/form code it never renders. Pricing
// and docs live here; product/list/hub, article and form templates live in
// templates-more-pages.tsx, templates-more-article.tsx and
// templates-more-form.tsx. Shared primitives, sections and previews are
// imported from their own modules, never from templates.tsx, so there is no
// circular import with the landing template.

function PricingTemplate({ page }: { page: PricingPage }) {
  const plan = page.plans[0];
  return (
    <>
      <section>
        <div className={`${CONTAINER} py-10 text-center md:py-14`}>
          <p className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3.5 py-1.5 text-[13px] font-medium text-muted-foreground">
            <span className="size-2 rounded-full bg-brand" aria-hidden="true" />
            Pricing · billing opening soon
          </p>
          <h1 className={`mx-auto mt-5 max-w-3xl ${TYPE.display}`}>Simple pricing, opening soon</h1>
          <p className={`mx-auto mt-4 max-w-2xl ${TYPE.lead} text-muted-foreground`}>{page.lead}</p>
          <div className="mt-5 flex flex-wrap justify-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-mint px-3 py-1.5 text-[13px] font-semibold text-brand-strong">
              <CircleCheck className="size-4" aria-hidden="true" /> Website chat live today
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-marigold-soft px-3 py-1.5 text-[13px] font-semibold text-marigold-ink">
              <Clock className="size-4" aria-hidden="true" /> WhatsApp, voice calls &amp; Telugu —
              Coming soon
            </span>
          </div>
        </div>
      </section>

      <section className="pb-8 md:pb-12">
        <div className={`${CONTAINER} grid gap-4 lg:grid-cols-3`}>
          {/* Free beta — the only plan that exists today */}
          <article className="flex flex-col rounded-2xl border-2 border-brand bg-card p-6 shadow-[var(--shadow)]">
            <div className="flex items-start justify-between gap-3">
              <h2 className={TYPE.subTitle}>{plan?.name ?? "Free beta"}</h2>
              <span className="rounded-full bg-mint px-2.5 py-1 text-xs font-semibold text-brand-strong">
                Live today
              </span>
            </div>
            <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
              For a single local shop, clinic or studio getting started.
            </p>
            <p className="mt-4 border-y border-border py-3">
              <span className="rounded-md bg-mint px-2.5 py-1 text-[13px] font-semibold text-brand-strong">
                Free during beta — no payment details
              </span>
            </p>
            <ul className="mt-4 grid flex-1 content-start gap-3">
              {(plan?.items ?? []).map((item) => (
                <li key={item} className="flex items-start gap-2.5 text-[15px] leading-relaxed">
                  <Check className="mt-0.5 size-5 shrink-0 text-brand" aria-hidden="true" />
                  {item}
                </li>
              ))}
              <li className="flex items-start gap-2.5 text-[15px] leading-relaxed text-muted-foreground">
                <Clock className="mt-0.5 size-5 shrink-0 text-marigold-ink" aria-hidden="true" />
                WhatsApp, voice calls &amp; Telugu (Coming soon)
              </li>
            </ul>
            <Link
              to={PRIMARY_CTA.to}
              className="mt-6 inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-primary px-6 text-[15px] font-semibold text-primary-foreground transition hover:bg-brand-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {PRIMARY_CTA.label} — free beta
              <ArrowRight className="size-4" aria-hidden="true" />
            </Link>
          </article>

          {/* Paid plans — not open yet, no invented tiers or prices */}
          <article className="flex flex-col rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow)]">
            <h2 className={TYPE.subTitle}>Paid plans</h2>
            <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
              For growing and multi-location businesses, when billing opens.
            </p>
            <p className="mt-4 border-y border-border py-3">
              <span className="rounded-md bg-muted px-2.5 py-1 text-[13px] font-semibold text-muted-foreground">
                Price announced at launch
              </span>
            </p>
            <ul className="mt-4 grid flex-1 content-start gap-3">
              {page.notes.map((note) => (
                <li key={note} className="flex items-start gap-2.5 text-[15px] leading-relaxed">
                  <Check className="mt-0.5 size-5 shrink-0 text-brand" aria-hidden="true" />
                  {note}
                </li>
              ))}
            </ul>
            <a
              href={`mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent("Notify me when OraOne pricing launches")}`}
              className="mt-6 inline-flex h-12 items-center justify-center rounded-xl border border-border bg-card px-6 text-[15px] font-semibold transition hover:border-brand/40 hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Notify me at launch
            </a>
          </article>

          {/* Talk to us */}
          <article className="flex flex-col overflow-hidden rounded-2xl border border-border bg-card shadow-[var(--shadow)]">
            <img
              src={LANDING_PHOTOS.inbox.src}
              alt={LANDING_PHOTOS.inbox.alt}
              width={960}
              height={640}
              loading="lazy"
              decoding="async"
              className="aspect-[16/9] w-full object-cover"
            />
            <div className="flex flex-1 flex-col p-6">
              <h2 className={TYPE.subTitle}>Questions first?</h2>
              <p className="mt-1.5 flex-1 text-sm leading-relaxed text-muted-foreground">
                Paid plans are not yet available, so there is no hidden price list. Email us and we
                will reply — or view the sample demo first (example data).
              </p>
              <div className="mt-5 grid gap-2.5">
                <a
                  href={`mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent("OraOne pricing question")}`}
                  className="inline-flex h-12 items-center justify-center break-all rounded-xl border border-border bg-card px-4 text-[15px] font-semibold transition hover:border-brand/40 hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  Email {CONTACT_EMAIL}
                </a>
                <Link
                  to={SECONDARY_CTA.to}
                  className="inline-flex h-12 items-center justify-center rounded-xl px-4 text-[15px] font-semibold text-brand-strong underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  {SECONDARY_CTA.label}
                </Link>
              </div>
            </div>
          </article>
        </div>
      </section>

      <section className="pb-10 md:pb-14">
        <div className={`${CONTAINER} grid gap-4 lg:grid-cols-2`}>
          <div className="rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow)]">
            <h2 className={TYPE.subTitle}>What is included</h2>
            <p className="mt-1 text-sm text-muted-foreground">Available today in the free beta.</p>
            <ul className="mt-5 grid gap-4 sm:grid-cols-2">
              {[
                "Instant website chat widget",
                "Automatic lead capture (name, service, preferred time)",
                "Front Desk Inbox for your team",
                "Knowledge base for timings & services",
                "Passwordless email sign-in",
                "Answers grounded in your documents",
              ].map((item) => (
                <li key={item} className="flex items-start gap-2.5 text-[15px] leading-relaxed">
                  <CircleCheck className="mt-0.5 size-5 shrink-0 text-brand" aria-hidden="true" />
                  {item}
                </li>
              ))}
            </ul>
          </div>
          <div className="rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow)]">
            <h2 className={TYPE.subTitle}>Frequently asked questions</h2>
            <p className="mt-1 text-sm text-muted-foreground">Quick answers about early access.</p>
            <div className="mt-4">
              <Faqs items={page.faqs} />
            </div>
          </div>
        </div>
      </section>
    </>
  );
}

function DocsTemplate({ page }: { page: DocsPage }) {
  return (
    <div
      className={`${CONTAINER} grid grid-cols-1 gap-8 py-10 lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-12 lg:py-14`}
    >
      <aside aria-label="Documentation" className="min-w-0 lg:sticky lg:top-24 lg:self-start">
        <nav className="grid grid-cols-2 gap-x-4 gap-y-5 md:grid-cols-4 lg:grid-cols-1 lg:gap-5">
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
                      className={`block rounded-lg px-3 py-2 ${TYPE.small} leading-snug focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${item.to === page.path ? "bg-primary/10 font-medium text-primary" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"}`}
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
        <h1 className={`mt-4 ${TYPE.pageTitle}`}>{page.title.split(" | ")[0]}</h1>
        <p
          role="note"
          className="mt-5 rounded-xl border border-border bg-muted/40 p-4 text-sm leading-relaxed text-foreground/85"
        >
          AI Chat is in free beta. Guides describe the intended setup; steps are not yet verified
          for production use.
        </p>
        <p className={`mt-4 ${TYPE.lead} text-muted-foreground`}>{page.lead}</p>
        <div className="mt-8 grid gap-7">
          {page.sections.map((section, index) => (
            <section key={section.heading} aria-labelledby={`sec-${index}`} className="min-w-0">
              <h2 id={`sec-${index}`} className={`${TYPE.subTitle}`}>
                {section.heading}
              </h2>
              {section.body.map((p) => (
                <p key={p} className={`mt-3 ${TYPE.body} text-foreground/85`}>
                  {p}
                </p>
              ))}
              {section.list && (
                <ul className="mt-4 grid min-w-0 gap-2.5">
                  {section.list.map((item) => (
                    <li key={item} className="min-w-0">
                      <code
                        className={`block overflow-x-auto whitespace-pre rounded-xl border border-border bg-muted/50 px-4 py-3 font-mono ${TYPE.caption} leading-relaxed text-foreground`}
                      >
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
          <aside className="mt-8 flex gap-3.5 rounded-2xl border border-primary/20 bg-primary/[0.04] p-5 text-foreground">
            <CircleCheck className="mt-1 size-6 shrink-0 text-primary" aria-hidden="true" />
            <div>
              <p className={`${TYPE.cardTitle}`}>Check it works</p>
              <p className={`mt-1.5 ${TYPE.small} text-foreground/85`}>{page.checkpoint}</p>
            </div>
          </aside>
        )}
        {page.next && (
          <div className="mt-7 border-t border-border pt-5">
            <Link
              to={page.next.to}
              className="group flex items-center justify-between gap-4 rounded-2xl border border-border bg-card p-5 transition-colors hover:border-primary/30 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <span>
                <span className="block text-[13px] font-semibold uppercase leading-none tracking-[0.08em] text-muted-foreground">
                  Next
                </span>
                <span className={`mt-2 block ${TYPE.cardTitle}`}>{page.next.label}</span>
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
