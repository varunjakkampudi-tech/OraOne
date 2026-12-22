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
import { photoForUseCase } from "@/components/site/images";
import { HeroVisual } from "@/components/site/templates-previews";
import { CONTAINER, TYPE } from "@/components/site/layout";
import { Button } from "@/components/ui/button";
import { homePage } from "@/content/site/home";
import { STATUS_LABEL } from "@/content/site/navigation";
import type { Status } from "@/content/site/types";
import { pageHead } from "@/lib/oraone";
import { SITE_TAGLINE } from "@/lib/site";

// Theme v3 homepage: white ground, ink type, indigo actions, and a built
// product panel (inbox + cited answer + lead details) instead of a photo.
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
      {/* Hero */}
      <section className="selected-hero">
        <div
          className={`${CONTAINER} grid items-start gap-8 py-10 md:py-14 lg:grid-cols-[minmax(0,356px)_minmax(0,1fr)] lg:gap-8 lg:py-12`}
        >
          <div className="min-w-0">
            <p className={`inline-flex items-center gap-2 ${TYPE.eyebrow} text-brand-strong`}>
              <span className="size-1.5 rounded-full bg-success" aria-hidden="true" />
              {home.eyebrow}
            </p>
            <h1 className={`mt-4 ${TYPE.display}`}>
              Your <span className="accent">AI front desk</span> for Indian small businesses.
            </h1>
            <p className={`mt-4 ${TYPE.lead} text-muted-foreground`}>{hero.lead}</p>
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
              <p className={`mt-4 max-w-md ${TYPE.small} text-muted-foreground`}>{hero.note}</p>
            ) : null}
          </div>
          <HeroVisual />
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
                <h3 className={`mt-4 ${TYPE.cardTitle}`}>{step.title}</h3>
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
                  <h3 className={`mt-4 ${TYPE.cardTitle}`}>{item.title}</h3>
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
            {home.useCases.map((item) => {
              const photo = photoForUseCase(item.industry)!;
              return (
                <li
                  key={item.industry}
                  className="overflow-hidden rounded-xl border border-border bg-background"
                >
                  <img
                    src={photo.src}
                    alt={photo.alt}
                    width={960}
                    height={640}
                    loading="lazy"
                    decoding="async"
                    className="aspect-[16/9] w-full object-cover"
                  />
                  <div className="p-5">
                    <h3 className={TYPE.cardTitle}>{item.industry}</h3>
                    <p className="mt-2.5 leading-relaxed text-muted-foreground">{item.problem}</p>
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
              );
            })}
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
                <summary
                  className={`flex min-h-14 cursor-pointer list-none items-center justify-between gap-4 py-4 ${TYPE.cardTitle} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden`}
                >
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
          <h2 className={`mx-auto max-w-2xl ${TYPE.sectionTitle}`}>{home.cta.title}</h2>
          <p className={`mx-auto mt-4 max-w-2xl ${TYPE.lead} text-muted-foreground`}>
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
  head: () => pageHead(SITE_TAGLINE, "/"),
  component: HomePage,
});
