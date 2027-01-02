import { createFileRoute, Link } from "@tanstack/react-router";
import {
  ArrowRight,
  BookOpen,
  Globe,
  Inbox,
  Languages,
  MessageSquare,
  PhoneCall,
  Plus,
  Store,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { SiteLayout } from "@/components/site/SiteLayout";
import { IconTile } from "@/components/site/IconTile";
import {
  LANDING_PHOTOS,
  PHOTO_SIZES_CARD,
  PHOTO_SIZES_HALF,
  photoForUseCase,
  photoSrcSet,
} from "@/components/site/images";
import { CONTAINER, TYPE } from "@/components/site/layout";
import { Button } from "@/components/ui/button";
import { homePage } from "@/content/site/home";
import type { Status } from "@/content/site/types";
import { pageHead } from "@/lib/oraone";
import { SITE_TAGLINE } from "@/lib/site";

// Stitch homepage (2026-12-23): canvas ground, deep-teal actions, marigold
// accents, photo-led hero and cards.
// Copy stays data-driven from src/content/site so the truthful status
// wording (free beta, billing off, channels planned) cannot drift.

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
      {available ? "Live today" : "Coming soon"}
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
      <p className={`${TYPE.eyebrow} text-brand-strong`}>{eyebrow}</p>
      <h2 className={`mt-2 ${TYPE.sectionTitle}`}>{title}</h2>
      {lead ? <p className={`mt-3 ${TYPE.lead} text-muted-foreground`}>{lead}</p> : null}
    </div>
  );
}

export function HomePage() {
  const home = homePage;
  const { hero } = home;

  return (
    <SiteLayout>
      {/* Hero — Stitch landing: copy left, photo right (photo first on mobile) */}
      <section>
        <div
          className={`${CONTAINER} flex flex-col gap-6 py-6 md:grid md:grid-cols-2 md:items-center md:gap-8 md:py-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-10 lg:py-14`}
        >
          <div className="order-2 min-w-0 md:order-1">
            <h1 className={TYPE.display}>{hero.title}</h1>
            <p className={`mt-4 max-w-xl ${TYPE.lead} text-muted-foreground`}>{hero.lead}</p>
            <div className="mt-6 flex flex-row items-center gap-2.5 sm:gap-3">
              <Button
                asChild
                size="lg"
                className="h-11 flex-1 whitespace-nowrap rounded-xl px-4 text-sm font-semibold sm:flex-none sm:px-5"
              >
                <Link to={hero.primary.to}>
                  {hero.primary.label}
                  <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
              {hero.secondary ? (
                <Button
                  asChild
                  size="lg"
                  variant="outline"
                  className="h-11 flex-1 whitespace-nowrap rounded-xl bg-card px-4 text-sm font-semibold sm:flex-none sm:px-5"
                >
                  <Link to={hero.secondary.to}>{hero.secondary.label}</Link>
                </Button>
              ) : null}
            </div>
            {hero.note ? (
              <p className={`mt-3 ${TYPE.small} text-muted-foreground`}>{hero.note}</p>
            ) : null}
            <ul className="mt-6 grid grid-cols-3 gap-2 text-center sm:gap-3 md:grid-cols-1 md:gap-2.5 md:text-left lg:flex lg:flex-wrap lg:gap-x-5 lg:gap-y-2">
              {[
                { icon: MessageSquare, label: "Website chat live today" },
                { icon: Zap, label: "Setup in minutes" },
                { icon: Languages, label: "WhatsApp, voice & Telugu — Coming soon" },
              ].map((item) => (
                <li
                  key={item.label}
                  className="flex flex-col items-center gap-2 rounded-2xl border border-border bg-card px-2 py-3 text-[13px] font-medium leading-snug md:flex-row md:border-0 md:bg-transparent md:p-0 md:text-sm"
                >
                  <item.icon className="size-5 shrink-0 text-brand" aria-hidden="true" />
                  {item.label}
                </li>
              ))}
            </ul>
          </div>
          <img
            src={LANDING_PHOTOS.hero.src}
            srcSet={photoSrcSet(LANDING_PHOTOS.hero)}
            sizes={PHOTO_SIZES_HALF}
            alt={LANDING_PHOTOS.hero.alt}
            width={LANDING_PHOTOS.hero.width}
            height={LANDING_PHOTOS.hero.height}
            fetchPriority="high"
            decoding="async"
            className="order-1 aspect-[4/3] w-full rounded-2xl border border-border bg-muted object-cover shadow-[var(--shadow)] md:order-2 md:aspect-[4/3] lg:aspect-[16/11]"
          />
        </div>
      </section>

      {/* Built for local businesses — photo cards */}
      <section className="pb-10 md:pb-14">
        <div className={CONTAINER}>
          <h2 className={TYPE.sectionTitle}>Built for local businesses</h2>
          <ul className="mt-6 grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-4">
            {[
              {
                title: "Salons & Studios",
                text: "Take booking requests while you work.",
                img: LANDING_PHOTOS.salons.src,
                alt: LANDING_PHOTOS.salons.alt,
                width: LANDING_PHOTOS.salons.width,
                height: LANDING_PHOTOS.salons.height,
                to: "/solutions/small-business",
              },
              {
                title: "Clinics & Doctors",
                text: "Answer timings and visit questions fast.",
                img: LANDING_PHOTOS.clinics.src,
                alt: LANDING_PHOTOS.clinics.alt,
                width: LANDING_PHOTOS.clinics.width,
                height: LANDING_PHOTOS.clinics.height,
                to: "/solutions/customer-support",
              },
              {
                title: "Retail & Boutiques",
                text: "Answer stock and price questions from your price list.",
                img: LANDING_PHOTOS.retail.src,
                alt: LANDING_PHOTOS.retail.alt,
                width: LANDING_PHOTOS.retail.width,
                height: LANDING_PHOTOS.retail.height,
                to: "/solutions/lead-generation",
              },
              {
                title: "Home Services",
                text: "Capture repair enquiries, day or night.",
                img: LANDING_PHOTOS.homeServices.src,
                alt: LANDING_PHOTOS.homeServices.alt,
                width: LANDING_PHOTOS.homeServices.width,
                height: LANDING_PHOTOS.homeServices.height,
                to: "/solutions/sales",
              },
            ].map((card) => (
              <li key={card.title}>
                <Link
                  to={card.to}
                  className="group block overflow-hidden rounded-2xl border border-border bg-card shadow-[var(--shadow)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  <img
                    src={card.img}
                    srcSet={photoSrcSet({ src: card.img, width: card.width })}
                    sizes="(max-width: 640px) 50vw, 25vw"
                    alt={card.alt}
                    width={card.width}
                    height={card.height}
                    loading="lazy"
                    decoding="async"
                    className="aspect-[4/3] w-full bg-muted object-cover transition-transform duration-300 group-hover:scale-[1.03]"
                  />
                  <span className="block p-4">
                    <span className={`block ${TYPE.cardTitle}`}>{card.title}</span>
                    <span className="mt-1 block text-sm leading-relaxed text-muted-foreground">
                      {card.text}
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>

          {/* Three steps strip */}
          <ol className="mt-4 grid gap-3 rounded-2xl border border-border bg-card p-5 shadow-[var(--shadow)] md:grid-cols-3 md:p-6">
            {[
              {
                icon: Store,
                title: "1. Add your business",
                text: "Share your services, timings and location once.",
              },
              {
                icon: MessageSquare,
                title: "2. OraOne answers customers",
                text: "Replies on your website chat and captures the lead.",
              },
              {
                icon: Inbox,
                title: "3. You get leads",
                text: "Enquiries and summaries land in your inbox.",
              },
            ].map((step) => (
              <li key={step.title} className="flex gap-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-mint text-brand">
                  <step.icon className="size-5" aria-hidden="true" />
                </span>
                <span>
                  <span className={`block ${TYPE.cardTitle}`}>{step.title}</span>
                  <span className="mt-1 block text-sm leading-relaxed text-muted-foreground">
                    {step.text}
                  </span>
                </span>
              </li>
            ))}
          </ol>

          {/* Sample inbox preview + photo */}
          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <div className="overflow-hidden rounded-2xl border border-border bg-card shadow-[var(--shadow)]">
              <div className="flex items-center justify-between border-b border-border px-5 py-3">
                <p className="flex items-center gap-2 text-sm font-semibold">
                  <span className="flex gap-1.5" aria-hidden="true">
                    <span className="size-2.5 rounded-full bg-border" />
                    <span className="size-2.5 rounded-full bg-border" />
                    <span className="size-2.5 rounded-full bg-border" />
                  </span>
                  Front Desk Inbox
                </p>
                <span className="rounded-full bg-mint px-2.5 py-1 text-xs font-semibold text-brand-strong">
                  Sample
                </span>
              </div>
              <ul className="divide-y divide-border">
                {[
                  {
                    name: "Priya Sharma",
                    meta: "Website chat · 2m ago",
                    text: "Asked to book a haircut & blow-dry tomorrow, 11:30 AM — awaiting your confirmation.",
                    chip: "Today",
                  },
                  {
                    name: "Karthik Reddy",
                    meta: "Website chat · 14m ago",
                    text: "Asked about AC servicing slot for Friday afternoon.",
                    chip: "Lead captured",
                  },
                  {
                    name: "Ananya Rao",
                    meta: "Website chat · 28m ago",
                    text: "Asked for a dental check-up today, 5:00 PM — awaiting your confirmation.",
                    chip: "Today",
                  },
                ].map((row) => (
                  <li key={row.name} className="flex items-start justify-between gap-3 px-5 py-4">
                    <span className="min-w-0">
                      <span className="block text-sm font-semibold">
                        {row.name}{" "}
                        <span className="font-normal text-muted-foreground">{row.meta}</span>
                      </span>
                      <span className="mt-0.5 block text-sm text-muted-foreground">{row.text}</span>
                    </span>
                    <span
                      className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold ${row.chip === "Today" ? "bg-mint text-brand-strong" : "bg-marigold-soft text-marigold-ink"}`}
                    >
                      {row.chip}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
                Example enquiries — not real customers.{" "}
                <Link
                  to="/demo"
                  className="font-semibold text-brand-strong underline-offset-4 hover:underline"
                >
                  View sample demo
                </Link>
              </p>
            </div>
            <img
              src={LANDING_PHOTOS.inbox.src}
              srcSet={photoSrcSet(LANDING_PHOTOS.inbox)}
              sizes={PHOTO_SIZES_HALF}
              alt={LANDING_PHOTOS.inbox.alt}
              width={LANDING_PHOTOS.inbox.width}
              height={LANDING_PHOTOS.inbox.height}
              loading="lazy"
              decoding="async"
              className="h-full min-h-64 w-full rounded-2xl border border-border bg-muted object-cover shadow-[var(--shadow)]"
            />
          </div>
        </div>
      </section>

      {/* How it works */}
      <section className="py-9 md:py-12">
        <div className={CONTAINER}>
          <SectionHeading
            eyebrow="How it works"
            title="From your documents to a working assistant"
            lead="No developer needed. Test the answers yourself before anything goes live on your site."
          />
          <ol className="mt-6 grid gap-3 md:grid-cols-3">
            {home.steps.map((step, index) => (
              <li key={step.title} className="rounded-xl border border-border bg-card p-4">
                <span className="grid size-9 place-items-center rounded-full bg-brand-soft font-bold text-brand-strong">
                  {index + 1}
                </span>
                <h3 className={`mt-4 ${TYPE.cardTitle}`}>{step.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{step.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* Capabilities with honest status */}
      <section className="border-y border-border bg-muted/60 py-9 md:py-12">
        <div className={CONTAINER}>
          <SectionHeading
            eyebrow="Capabilities"
            title="What works today — and what is planned"
            lead="Anything not live yet is labelled Coming soon. Planned channels need setup and testing before they can go live."
          />
          <ul className="mt-6 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {home.capabilities.map((item, index) => {
              const Icon = CAPABILITY_ICONS[index] ?? MessageSquare;
              return (
                <li
                  key={item.title}
                  className="flex flex-col rounded-xl border border-border bg-card p-4"
                >
                  <div className="flex items-start justify-between gap-3">
                    <IconTile icon={Icon} />
                    <StatusBadge status={item.status} />
                  </div>
                  <h3 className={`mt-4 ${TYPE.cardTitle}`}>{item.title}</h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
                    {item.text}
                  </p>
                </li>
              );
            })}
          </ul>
        </div>
      </section>

      {/* Illustrative use cases */}
      <section className="py-9 md:py-12">
        <div className={CONTAINER}>
          <SectionHeading
            eyebrow="Use cases"
            title="Built for businesses that answer the same questions daily"
            lead="Illustrative examples of the intended workflow — not customers or results."
          />
          <ul className="mt-6 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {home.useCases.map((item) => {
              const photo = photoForUseCase(item.industry)!;
              return (
                <li
                  key={item.industry}
                  className="overflow-hidden rounded-xl border border-border bg-card"
                >
                  <img
                    src={photo.src}
                    srcSet={photoSrcSet(photo)}
                    sizes={PHOTO_SIZES_CARD}
                    alt={photo.alt}
                    width={photo.width}
                    height={photo.height}
                    loading="lazy"
                    decoding="async"
                    className="aspect-[16/9] w-full bg-muted object-cover"
                  />
                  <div className="p-5">
                    <h3 className={TYPE.cardTitle}>{item.industry}</h3>
                    <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
                      {item.problem}
                    </p>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      </section>

      {/* FAQ */}
      <section className="border-t border-border py-9 md:py-12">
        <div className={`${CONTAINER} grid gap-10 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)]`}>
          <SectionHeading
            eyebrow="Questions"
            title="Straight answers"
            lead="What works, what it costs, and what is still on the roadmap."
          />
          <div className="min-w-0">
            {home.faqs.map((faq) => (
              <details key={faq.q} className="group border-b border-border first:border-t">
                <summary
                  className={`flex min-h-12 cursor-pointer list-none items-center justify-between gap-4 py-3 ${TYPE.cardTitle} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden`}
                >
                  {faq.q}
                  <Plus
                    className="size-5 shrink-0 text-muted-foreground transition-transform group-open:rotate-45"
                    aria-hidden="true"
                  />
                </summary>
                <p className="max-w-2xl pb-4 text-sm leading-relaxed text-muted-foreground">
                  {faq.a}
                </p>
              </details>
            ))}
          </div>
        </div>
      </section>

      {/* Closing CTA */}
      <section className="border-t border-border bg-muted/60 py-9 md:py-12">
        <div className={`${CONTAINER} text-center`}>
          <h2 className={`mx-auto max-w-2xl ${TYPE.sectionTitle}`}>{home.cta.title}</h2>
          <p className={`mx-auto mt-4 max-w-2xl ${TYPE.lead} text-muted-foreground`}>
            {home.cta.text}
          </p>
          <div className="mx-auto mt-6 flex max-w-md flex-row justify-center gap-2.5 sm:max-w-none sm:gap-3">
            <Button
              asChild
              size="lg"
              className="h-11 flex-1 whitespace-nowrap rounded-xl px-4 text-sm font-semibold sm:flex-none sm:px-5"
            >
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
                className="h-11 flex-1 whitespace-nowrap rounded-xl bg-card px-4 text-sm font-semibold sm:flex-none sm:px-5"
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
  head: () => {
    const head = pageHead(SITE_TAGLINE, "/");
    return {
      ...head,
      // The hero photo is the LCP element; preload it alongside the
      // fetchPriority="high" <img> so it starts before body parsing.
      links: [
        ...head.links,
        {
          rel: "preload",
          href: LANDING_PHOTOS.hero.src,
          as: "image",
          fetchPriority: "high",
          imageSrcSet: photoSrcSet(LANDING_PHOTOS.hero),
          imageSizes: PHOTO_SIZES_HALF,
        },
      ],
    };
  },
  component: HomePage,
});
