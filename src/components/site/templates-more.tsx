import { Link } from "@tanstack/react-router";
import { ArrowRight, Check, CircleCheck } from "lucide-react";
import { DOCS_TREE } from "@/content/site/navigation";
import type { DocsPage, PricingPage, SitePage } from "@/content/site/types";
import { CONTAINER, CONTACT_EMAIL, PRIMARY_CTA, SECONDARY_CTA, TYPE } from "./layout";
import { Eyebrow, PrimaryLink, Section } from "./templates-primitives";
import { Faqs } from "./templates-sections";
import { HubTemplate, ListTemplate, ProductTemplate } from "./templates-more-pages";
import { ArticleTemplate } from "./templates-more-article";
import { FormTemplate } from "./templates-more-form";

// Non-landing page templates, loaded lazily by SiteTemplate so the home page
// does not download pricing/docs/article/form code it never renders. Pricing
// and docs live here; product/list/hub, article and form templates live in
// templates-more-pages.tsx, templates-more-article.tsx and
// templates-more-form.tsx. Shared primitives, sections and previews are
// imported from their own modules, never from templates.tsx, so there is no
// circular import with the landing template.

function PricingTemplate({ page }: { page: PricingPage }) {
  return (
    <>
      <section className="pricing-selected border-b border-border bg-background">
        <div className={`${CONTAINER} py-10 md:py-14`}>
          <div className="mx-auto max-w-3xl text-center">
            <Eyebrow>{page.eyebrow}</Eyebrow>
            <h1 className={`mt-4 ${TYPE.display}`}>
              Free during the beta. Pricing announced later.
            </h1>
            <p className={`mx-auto mt-4 max-w-2xl ${TYPE.lead} text-muted-foreground`}>
              {page.lead}
            </p>
          </div>
        </div>
      </section>
      <section className="py-8 md:py-12">
        <div className={`${CONTAINER} grid items-start gap-4 lg:grid-cols-12 lg:gap-5`}>
          <div className="grid gap-4 lg:col-span-7">
            {page.plans.map((plan) => (
              <article
                key={plan.name}
                className="plan-card featured rounded-2xl border border-primary bg-primary p-5 text-primary-foreground shadow-[0_24px_50px_-24px_rgb(79_70_229/0.55)] md:p-7"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-4">
                  <h2 className={`${TYPE.subTitle}`}>{plan.name}</h2>
                  <p className={`${TYPE.stat}`}>{plan.price}</p>
                </div>
                <p className="mt-3 max-w-xl text-[15px] leading-relaxed opacity-90">
                  {plan.summary}
                </p>
                <ul className="mt-6 grid gap-x-6 gap-y-3 sm:grid-cols-2">
                  {plan.items.map((item) => (
                    <li key={item} className="flex items-start gap-3 text-[15px] leading-relaxed">
                      <Check className="mt-0.5 size-5 shrink-0 opacity-80" aria-hidden="true" />
                      {item}
                    </li>
                  ))}
                </ul>
                {/* On the indigo card the primary action inverts to white;
                    the shared primary/secondary pair is styled for light ground. */}
                <div className="mt-7 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
                  <Link
                    to={plan.cta.to}
                    className="inline-flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-white px-6 text-[15px] font-semibold leading-none text-primary shadow-sm transition hover:bg-white/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white sm:w-auto"
                  >
                    {plan.cta.label}
                    <ArrowRight className="size-4" aria-hidden="true" />
                  </Link>
                  <Link
                    to={SECONDARY_CTA.to}
                    className="inline-flex h-12 w-full items-center justify-center gap-2 rounded-xl border border-white/40 px-6 text-[15px] font-semibold leading-none text-white transition hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white sm:w-auto"
                  >
                    {SECONDARY_CTA.label}
                  </Link>
                </div>
                <p className="mt-4 text-sm leading-relaxed opacity-80">
                  No card or payment details, nothing charged in beta, no paid checkout.
                </p>
              </article>
            ))}
            <ul className="grid gap-3 rounded-2xl border border-border bg-muted/30 p-5 text-[15px] leading-relaxed text-foreground/85">
              {page.notes.map((note) => (
                <li key={note} className="flex items-start gap-3">
                  <CircleCheck className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
                  {note}
                </li>
              ))}
            </ul>
          </div>
          <aside className="overflow-hidden rounded-2xl border border-border bg-background lg:col-span-5">
            <img
              src="/media/photos/india-electronics-shop.webp"
              alt="Retail assistant helping a customer at the shop counter"
              width={960}
              height={640}
              loading="lazy"
              decoding="async"
              className="aspect-[16/9] w-full object-cover"
            />
            <div className="p-5 md:p-6">
              <h2 className={`${TYPE.subTitle}`}>Start free</h2>
              <p className="mt-2.5 text-[15px] leading-relaxed text-muted-foreground">
                Paid plans are not yet available, so no hidden price list. Free beta account by
                email code — no password, no payment details.
              </p>
              <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
                <PrimaryLink link={PRIMARY_CTA} />
                <a
                  href={`mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent("OraOne question")}`}
                  className="inline-flex h-12 w-full items-center justify-center gap-2 break-all rounded-xl border border-border bg-background px-6 text-[15px] font-semibold leading-none text-foreground hover:border-primary/40 hover:bg-muted/50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring sm:w-auto"
                >
                  Email {CONTACT_EMAIL}
                </a>
              </div>
              <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
                Already have an account? Use Sign in above.
              </p>
            </div>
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
              className="group flex items-center justify-between gap-4 rounded-2xl border border-border bg-background p-5 transition-colors hover:border-primary/30 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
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
