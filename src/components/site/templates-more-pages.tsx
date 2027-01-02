import { Link } from "@tanstack/react-router";
import { ArrowRight, Check } from "lucide-react";
import type { HubPage, ListPage, ProductPage, Status } from "@/content/site/types";
import { CONTAINER, PRIMARY_CTA, SECONDARY_CTA, SECTION_Y, TYPE, showEyebrow } from "./layout";
import { capabilityIcon } from "./icons";
import { IconTile } from "./IconTile";
import {
  PHOTO_SIZES_CARD,
  PHOTO_SIZES_HALF,
  photoSrcSet,
  solutionImage,
  solutionPhoto,
} from "./images";
import {
  CtaBand,
  Eyebrow,
  PrimaryLink,
  SecondaryLink,
  Section,
  StatusBadge,
} from "./templates-primitives";
import { CapabilityGrid, Faqs, ProductFamily, Steps, UseCaseGrid } from "./templates-sections";
import { ChatDemo, Hero, Showcase } from "./templates-previews";

// Product, list (roadmap) and hub page templates. Only imported by
// templates-more.tsx, so they stay in the lazily loaded non-landing chunk.

export function ProductTemplate({ page }: { page: ProductPage }) {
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
            <figure className="overflow-hidden rounded-xl border border-border shadow-[var(--shadow)]">
              <img
                src={solutionImage(page.path)}
                srcSet={
                  solutionPhoto(page.path) ? photoSrcSet(solutionPhoto(page.path)!) : undefined
                }
                sizes={PHOTO_SIZES_HALF}
                alt={solutionPhoto(page.path)?.alt ?? ""}
                width={solutionPhoto(page.path)?.width ?? 960}
                height={solutionPhoto(page.path)?.height ?? 640}
                loading="eager"
                fetchPriority="high"
                decoding="async"
                className="block aspect-[16/9] h-auto w-full bg-muted object-cover md:aspect-[4/3]"
              />
            </figure>
          ) : (
            <ChatDemo />
          )
        }
      />
      {page.showcase && <Showcase />}
      <Section title="The problem it solves">
        <p className={`max-w-3xl ${TYPE.lead} text-muted-foreground`}>{page.problem}</p>
        <ul className="mt-6 grid gap-3.5 sm:gap-4 md:grid-cols-3">
          {page.outcomes.map((item) => (
            <li
              key={item}
              className="flex h-full items-start gap-3 rounded-2xl border border-border bg-card p-5"
            >
              <Check className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
              <span className="text-[15px] font-medium leading-relaxed">{item}</span>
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

const GROUP_NOTE: Partial<Record<Status, string>> = {
  available: "Built and ready to use.",
  active: "Built and ready to use.",
  "in-development": "Being built now.",
  planned: "Needs setup and testing; no dates promised.",
  vision: "Longer-term direction, not a commitment.",
};

export function ListTemplate({ page }: { page: ListPage }) {
  const groups: Status[] = ["available", "active", "in-development", "planned", "vision"];
  return (
    <>
      <div className={`${CONTAINER} py-10 md:py-14`}>
        <div className="grid items-center gap-6 md:grid-cols-2 md:gap-10">
          <div className="max-w-3xl">
            {showEyebrow(page.eyebrow, page.title.split(" | ")[0] ?? "") && (
              <Eyebrow>{page.eyebrow}</Eyebrow>
            )}
            <h1 className={`mt-3 ${TYPE.display}`}>{page.title.split(" | ")[0]}</h1>
            <p className={`mt-4 ${TYPE.lead} text-muted-foreground`}>{page.lead}</p>
            <div className="mt-6 flex flex-row gap-2.5 sm:flex-wrap sm:gap-3">
              <PrimaryLink link={PRIMARY_CTA} />
              <SecondaryLink link={SECONDARY_CTA} />
            </div>
          </div>
          <img
            src="/media/photos/boutique-customers.webp"
            srcSet={photoSrcSet({ src: "/media/photos/boutique-customers.webp", width: 960 })}
            sizes={PHOTO_SIZES_HALF}
            alt="Boutique customers browsing clothes with help from the shop team"
            width={960}
            height={640}
            loading="eager"
            fetchPriority="high"
            decoding="async"
            className="aspect-[16/9] w-full rounded-2xl border border-border bg-muted object-cover md:aspect-[4/3]"
          />
        </div>
        <div className="mt-10 grid gap-8 md:mt-12 md:gap-10">
          {groups.map((status) => {
            const items = page.items.filter((item) => item.status === status);
            if (items.length === 0) return null;
            return (
              <section key={status} aria-labelledby={`g-${status}`}>
                <h2 id={`g-${status}`} className="flex flex-wrap items-center gap-3">
                  <StatusBadge status={status} />
                  <span className="text-[15px] font-normal leading-relaxed text-muted-foreground">
                    {GROUP_NOTE[status]}
                  </span>
                </h2>
                <ul className="mt-4 divide-y divide-border overflow-hidden rounded-2xl border border-border bg-card">
                  {items.map((item) => (
                    <li
                      key={item.id}
                      className="grid gap-2 px-5 py-3.5 transition-colors hover:bg-muted/30 md:grid-cols-[15rem_1fr] md:items-center md:gap-6"
                    >
                      <span className="flex items-center gap-3.5 text-[15px] font-semibold leading-snug tracking-tight">
                        <IconTile icon={capabilityIcon(item.title)} tone="muted" />
                        <span>{item.title}</span>
                      </span>
                      <span className={`${TYPE.small} text-muted-foreground`}>{item.text}</span>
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
        text="Sign up free, or view the sample demo first (example data)."
        primary={PRIMARY_CTA}
      />
    </>
  );
}

export function HubTemplate({ page }: { page: HubPage }) {
  return (
    <>
      <section className={SECTION_Y}>
        <div className={CONTAINER}>
          <div className="max-w-3xl">
            {showEyebrow(page.eyebrow, page.title.split(" | ")[0] ?? "") && (
              <Eyebrow>{page.eyebrow}</Eyebrow>
            )}
            <h1 className={`mt-3 ${TYPE.display}`}>{page.title.split(" | ")[0]}</h1>
            <p className={`mt-4 ${TYPE.lead} text-muted-foreground`}>{page.lead}</p>
            {page.path.startsWith("/docs") && (
              <p
                role="note"
                className="mt-6 rounded-lg border border-border bg-muted/40 p-4 text-sm leading-relaxed text-foreground/85"
              >
                Website AI Chat is live in free beta. WhatsApp, voice calls and Telugu are coming
                soon.
              </p>
            )}
          </div>
          <ul className="mt-8 grid gap-3.5 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
            {page.cards.map((card) => (
              <li key={card.to + card.title}>
                <Link
                  to={card.to}
                  className="group flex h-full flex-col overflow-hidden rounded-2xl border border-border bg-card transition hover:-translate-y-0.5 hover:border-primary/30 hover:shadow-[0_16px_36px_-24px_rgb(10_14_26/0.35)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring motion-reduce:hover:translate-y-0"
                >
                  {solutionImage(card.to) && (
                    <span className="block aspect-[16/9] overflow-hidden bg-muted">
                      <img
                        src={solutionImage(card.to)}
                        srcSet={
                          solutionPhoto(card.to) ? photoSrcSet(solutionPhoto(card.to)!) : undefined
                        }
                        sizes={PHOTO_SIZES_CARD}
                        alt=""
                        aria-hidden="true"
                        width={solutionPhoto(card.to)?.width ?? 960}
                        height={solutionPhoto(card.to)?.height ?? 640}
                        loading="lazy"
                        decoding="async"
                        className="h-full w-full bg-muted object-cover transition-transform duration-500 group-hover:scale-[1.03] motion-reduce:transition-none motion-reduce:group-hover:scale-100"
                      />
                    </span>
                  )}
                  <span className="flex flex-1 flex-col p-5">
                    {card.status && (
                      <span className="self-start">
                        <StatusBadge status={card.status} />
                      </span>
                    )}
                    <span className={`mt-3 ${TYPE.cardTitle} first:mt-0`}>{card.title}</span>
                    <span className={`mt-1.5 ${TYPE.small} text-muted-foreground`}>
                      {card.text}
                    </span>
                    <span className="mt-auto inline-flex items-center gap-2 pt-4 text-sm font-semibold text-primary">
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
