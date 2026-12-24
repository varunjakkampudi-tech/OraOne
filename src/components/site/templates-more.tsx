import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowRight, Bell, Check, CircleCheck, Clock } from "lucide-react";
import { useTurnstile } from "@/components/oraone/use-turnstile";
import { DOCS_TREE } from "@/content/site/navigation";
import { messageOf } from "@/lib/api/client";
import { subscribeNewsletter } from "@/lib/api/contact";
import type { DocsPage, PricingPage, SitePage } from "@/content/site/types";
import { CONTAINER, CONTACT_EMAIL, PRIMARY_CTA, SECONDARY_CTA, TYPE } from "./layout";
import { Eyebrow } from "./templates-primitives";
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

// Stitch pricing (2026-12-23): Starter / Growth / Pro cards, notify band,
// included + FAQ. Truthful version: every card is the same free beta today,
// paid plans are not yet available, no invented prices, limits or popularity
// claims — cards differ only by who they are for, and launch pricing is
// announced before any charge.
const PRICING_CARDS = [
  {
    name: "Starter",
    audience: "For a single local shop, clinic or studio.",
    featured: false,
    items: [
      "Website AI chat & lead capture",
      "Front Desk Inbox for your team",
      "Knowledge base for timings & services",
      "Passwordless email sign-in",
    ],
    comingSoon: "WhatsApp, voice calls & Telugu (Coming soon)",
  },
  {
    name: "Growth",
    audience: "For growing salons, clinics & studios with a team.",
    featured: true,
    items: [
      "Website AI chat & lead capture",
      "Team inbox, leads and analytics",
      "Answers grounded in your documents, with sources",
      "Staff replies from the inbox",
    ],
    comingSoon: "WhatsApp & voice calls (Coming soon)",
  },
  {
    name: "Pro",
    audience: "For multi-location businesses and startups.",
    featured: false,
    items: [
      "Website AI chat & lead capture",
      "REST API keys and webhooks",
      "Browser SDK and website widget",
      "Team invitations and roles",
    ],
    comingSoon: "WhatsApp, voice calls & Telugu (Coming soon)",
  },
] as const;

function PricingTemplate({ page }: { page: PricingPage }) {
  return (
    <>
      <section>
        <div className={`${CONTAINER} py-10 text-center md:py-14`}>
          <p className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3.5 py-1.5 text-[13px] font-medium text-muted-foreground">
            <span className="size-2 rounded-full bg-brand" aria-hidden="true" />
            Free beta is live today
          </p>
          <h1 className={`mx-auto mt-5 max-w-3xl ${TYPE.display}`}>
            Simple pricing, free during beta
          </h1>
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

      <section className="pb-4 md:pb-6">
        <div className={`${CONTAINER} grid gap-4 md:grid-cols-3`}>
          {PRICING_CARDS.map((card) => (
            <article
              key={card.name}
              className={`flex flex-col rounded-2xl bg-card p-5 shadow-[var(--shadow)] md:p-6 ${
                card.featured ? "border-2 border-brand" : "border border-border"
              }`}
            >
              <div className="flex items-start justify-between gap-3">
                <h2 className={TYPE.subTitle}>{card.name}</h2>
                {card.featured && (
                  <span className="shrink-0 rounded-full bg-mint px-2.5 py-1 text-xs font-semibold text-brand-strong">
                    For teams
                  </span>
                )}
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
                {card.audience}
              </p>
              <p className="mt-4 border-y border-border py-3">
                <span
                  className={`inline-block rounded-md px-2.5 py-1 text-[13px] font-semibold ${
                    card.featured ? "bg-mint text-brand-strong" : "bg-muted text-muted-foreground"
                  }`}
                >
                  Free during beta — price announced at launch
                </span>
              </p>
              <ul className="mt-4 grid flex-1 content-start gap-3">
                {card.items.map((item) => (
                  <li key={item} className="flex items-start gap-2.5 text-[15px] leading-relaxed">
                    <Check className="mt-0.5 size-5 shrink-0 text-brand" aria-hidden="true" />
                    {item}
                  </li>
                ))}
                <li className="flex items-start gap-2.5 text-[15px] leading-relaxed text-muted-foreground">
                  <Clock className="mt-0.5 size-5 shrink-0 text-marigold-ink" aria-hidden="true" />
                  {card.comingSoon}
                </li>
              </ul>
              <Link
                to={PRIMARY_CTA.to}
                className={`mt-6 inline-flex h-12 items-center justify-center gap-2 whitespace-nowrap rounded-xl px-3 text-sm font-semibold transition lg:px-5 lg:text-[15px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                  card.featured
                    ? "bg-primary text-primary-foreground hover:bg-brand-strong"
                    : "border border-border bg-card hover:border-brand/40 hover:bg-muted/60"
                }`}
              >
                {PRIMARY_CTA.label}
                <ArrowRight className="size-4" aria-hidden="true" />
              </Link>
            </article>
          ))}
        </div>
        <p
          className={`${CONTAINER} mt-4 text-center text-sm leading-relaxed text-muted-foreground`}
        >
          All three start as the same free beta today — paid plans are not yet available, and launch
          plans and limits will be published before any charge. Prefer to look first?{" "}
          <Link
            to={SECONDARY_CTA.to}
            className="font-semibold text-brand-strong underline-offset-4 hover:underline"
          >
            {SECONDARY_CTA.label}
          </Link>
        </p>
      </section>

      <PricingNotifyBand />

      <section className="pb-10 md:pb-14">
        <div className={`${CONTAINER} grid gap-4 lg:grid-cols-2`}>
          <div className="rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow)]">
            <h2 className={TYPE.subTitle}>What is included</h2>
            <p className="mt-1 text-sm text-muted-foreground">Available today in the free beta.</p>
            <ul className="mt-5 grid gap-4 sm:grid-cols-2">
              {[
                "Website chat widget for your site",
                "Lead capture (name, service, preferred time)",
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
            <ul className="mt-5 grid gap-2 border-t border-border pt-4">
              {page.notes.map((note) => (
                <li key={note} className="text-sm leading-relaxed text-muted-foreground">
                  {note}
                </li>
              ))}
            </ul>
          </div>
          <div className="rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow)]">
            <h2 className={TYPE.subTitle}>Frequently asked questions</h2>
            <p className="mt-1 text-sm text-muted-foreground">Quick answers about the free beta.</p>
            <div className="mt-4">
              <Faqs items={page.faqs} />
            </div>
          </div>
        </div>
      </section>
    </>
  );
}

function PricingNotifyBand() {
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [sentTo, setSentTo] = useState("");
  const [formError, setFormError] = useState("");
  const turnstile = useTurnstile("pricing-notify");
  return (
    <section className="pb-4 md:pb-6">
      <div className={CONTAINER}>
        <div className="grid items-center gap-5 rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow)] md:grid-cols-2 md:p-7">
          <div>
            <p className="inline-flex items-center gap-1.5 rounded-full bg-mint px-2.5 py-1 text-xs font-semibold text-brand-strong">
              <Bell className="size-3.5" aria-hidden="true" /> Pricing updates
            </p>
            <h2 className={`mt-3 ${TYPE.subTitle}`}>Get notified when pricing launches</h2>
            <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
              Paid plans are not yet available and no launch date has been announced. Join the
              OraOne updates list to be emailed the plan details when pricing is announced — no
              spam, no payment details.
            </p>
          </div>
          <form
            className="grid gap-2.5"
            onSubmit={async (event) => {
              event.preventDefault();
              setFormError("");
              setSentTo("");
              if (turnstile.guardMessage) {
                setFormError(turnstile.guardMessage);
                return;
              }
              const address = email.trim();
              setSending(true);
              try {
                await subscribeNewsletter({
                  email: address,
                  ...(turnstile.token ? { turnstile_token: turnstile.token } : {}),
                });
                setSentTo(address);
                setEmail("");
                turnstile.reset();
              } catch (err) {
                turnstile.reset();
                setFormError(
                  messageOf(err, "We couldn't add that address right now. Please try again."),
                );
              } finally {
                setSending(false);
              }
            }}
          >
            <div className="flex flex-row gap-2.5">
              <label className="sr-only" htmlFor="pricing-notify-email">
                Work email
              </label>
              <input
                id="pricing-notify-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@yourbusiness.in"
                aria-describedby="pricing-notify-note"
                className="h-12 min-w-0 flex-1 rounded-xl border border-border bg-background px-4 text-[15px] outline-none transition placeholder:text-muted-foreground hover:border-brand/40 focus-visible:border-brand focus-visible:ring-2 focus-visible:ring-ring/40"
              />
              <button
                type="submit"
                disabled={sending}
                className="h-12 shrink-0 whitespace-nowrap rounded-xl bg-primary px-5 text-[15px] font-semibold text-primary-foreground transition hover:bg-brand-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-60"
              >
                {sending ? "Sending…" : "Notify me"}
              </button>
            </div>
            {turnstile.element}
            {sentTo && (
              <p
                role="status"
                className="rounded-xl border border-border bg-muted/40 px-4 py-3 text-sm leading-relaxed"
              >
                Almost done — if {sentTo} is not already subscribed, a confirmation email is on its
                way. Open the confirmation link within 48 hours to complete your subscription.
              </p>
            )}
            {formError && (
              <p
                role="alert"
                className="rounded-xl border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm leading-relaxed text-destructive"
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
          </form>
          <p
            id="pricing-notify-note"
            className="text-[13px] leading-snug text-muted-foreground md:col-span-2"
          >
            We email a confirmation link first; you are only subscribed once you open it.
            Unsubscribe any time from the link in our emails.
          </p>
        </div>
      </div>
    </section>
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
          Website AI Chat is live in free beta. WhatsApp, voice calls and Telugu are coming soon.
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
