import { Link } from "@tanstack/react-router";
import { PORTFOLIO } from "@/content/site/portfolio";
import type { Capability, Faq, Step, UseCase } from "@/content/site/types";
import { CONTAINER, SECTION_Y, TYPE } from "./layout";
import { capabilityIcon, productIcon, stepIcon } from "./icons";
import { IconTile } from "./IconTile";
import { Eyebrow, StatusBadge } from "./templates-primitives";
import { PHOTO_SIZES_CARD, PHOTO_SIZES_WIDE, photoForUseCase, photoSrcSet } from "./images";

// Shared content sections (grids, steps, FAQs, roadmap) used by both the
// landing template and the lazily loaded non-landing templates.

export function CapabilityGrid({ items }: { items: Capability[] }) {
  return (
    <ul className="grid gap-3.5 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
      {items.map((item) => (
        <li
          key={item.title}
          className="flex h-full flex-col rounded-2xl border border-border bg-card p-5 transition-colors hover:border-primary/30"
        >
          <div className="flex items-start justify-between gap-3">
            <IconTile icon={capabilityIcon(item.title)} />
            <StatusBadge status={item.status} />
          </div>
          <h3 className={`mt-4 ${TYPE.cardTitle}`}>{item.title}</h3>
          <p className={`mt-1.5 ${TYPE.small} text-muted-foreground`}>{item.text}</p>
        </li>
      ))}
    </ul>
  );
}

export function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="grid gap-3.5 sm:gap-4 md:grid-cols-3">
      {steps.map((step, index) => (
        <li
          key={step.title}
          className="relative flex h-full flex-col rounded-2xl border border-border bg-card p-5"
        >
          <div className="flex items-center gap-3">
            <IconTile icon={stepIcon(index)} tone="muted" />
            <span className="text-[13px] font-semibold uppercase leading-none tracking-[0.08em] text-muted-foreground">
              Step {index + 1}
            </span>
          </div>
          <h3 className={`mt-4 ${TYPE.cardTitle}`}>{step.title}</h3>
          <p className={`mt-1.5 ${TYPE.small} text-muted-foreground`}>{step.text}</p>
        </li>
      ))}
    </ol>
  );
}

export function UseCaseGrid({ items }: { items: UseCase[] }) {
  return (
    <ul className="grid gap-3.5 sm:gap-4 md:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => {
        const photo = photoForUseCase(item.industry);
        return (
          <li
            key={item.industry}
            className={`group flex h-full flex-col overflow-hidden rounded-2xl border border-border bg-card ${items.length > 1 && items.length % 2 === 1 ? "md:last:col-span-2 lg:last:col-span-1" : ""}`}
          >
            {photo && (
              <img
                src={photo.src}
                srcSet={photoSrcSet(photo)}
                sizes={PHOTO_SIZES_CARD}
                alt={photo.alt}
                width={photo.width}
                height={photo.height}
                loading="lazy"
                decoding="async"
                className="aspect-[16/9] w-full bg-muted object-cover transition-transform duration-500 group-hover:scale-[1.03] motion-reduce:transition-none motion-reduce:group-hover:scale-100"
              />
            )}
            <div className="flex flex-1 flex-col p-5">
              <p className="text-[13px] font-semibold uppercase leading-none tracking-[0.08em] text-primary">
                {item.industry}
              </p>
              <h3 className={`mt-2.5 ${TYPE.cardTitle}`}>{item.problem}</h3>
              <p className={`mt-3 border-t border-border pt-3 ${TYPE.small} text-muted-foreground`}>
                <span className="font-semibold text-foreground">Assistant </span>
                {item.assistant}
              </p>
              <p className={`mt-2 ${TYPE.small} text-muted-foreground`}>
                <span className="font-semibold text-foreground">Your team </span>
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
        <details key={item.q} className="group border-b border-border">
          <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-6 rounded-md py-3 text-[15px] font-semibold leading-snug tracking-tight transition-colors hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring sm:text-base [&::-webkit-details-marker]:hidden">
            {item.q}
            <span
              aria-hidden="true"
              className="flex size-8 shrink-0 items-center justify-center rounded-full border border-border text-xl font-normal leading-none text-muted-foreground transition group-hover:border-primary/40 group-hover:text-primary group-open:rotate-45"
            >
              +
            </span>
          </summary>
          <p className={`max-w-2xl pb-4 pr-10 ${TYPE.small} text-muted-foreground`}>{item.a}</p>
        </details>
      ))}
    </div>
  );
}

/** Today vs roadmap, one row per capability, with an honest status on each. */
export function ProductFamily({ id = "roadmap" }: { id?: string; dark?: boolean }) {
  const muted = "text-muted-foreground";
  const box = "border-border bg-card";
  const groups: { title: string; note: string; items: typeof PORTFOLIO }[] = [
    {
      title: "Available today",
      note: "Website chat assistant, in free beta. Sign up free to create yours.",
      items: PORTFOLIO.filter((p) => p.status === "active"),
    },
    {
      title: "Roadmap — not live yet",
      note: "Coming soon — no promised order or dates. WhatsApp, voice calls and Telugu need setup and testing before release.",
      items: PORTFOLIO.filter((p) => p.status === "planned"),
    },
    {
      title: "Longer term",
      note: "Possible direction after the roadmap above.",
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
        <div className="grid items-center gap-6 md:grid-cols-2 md:gap-10">
          <div className="max-w-2xl">
            <Eyebrow>Roadmap</Eyebrow>
            <h2 id={`${id}-heading`} className={`mt-3 ${TYPE.sectionTitle}`}>
              What works today — and what is only planned
            </h2>
            <p className={`mt-3 ${TYPE.lead} ${muted}`}>
              Anything that is not live yet is labelled Coming soon.
            </p>
          </div>
          <img
            src="/media/photos/shop-owner-customer.webp"
            srcSet={photoSrcSet({ src: "/media/photos/shop-owner-customer.webp", width: 960 })}
            sizes={PHOTO_SIZES_WIDE}
            alt="Small shop owner talking with a customer in the shop"
            width={960}
            height={640}
            loading="lazy"
            decoding="async"
            className="aspect-[16/9] w-full rounded-2xl border border-border bg-muted object-cover"
          />
        </div>
        <div className="mt-8 grid gap-7 md:mt-10 md:gap-8">
          {groups.map((group) => (
            <div key={group.title}>
              <h3 className={`${TYPE.cardTitle}`}>{group.title}</h3>
              <p className={`mt-1.5 max-w-2xl ${TYPE.small} ${muted}`}>{group.note}</p>
              <ul className="mt-3.5 grid gap-3.5 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
                {group.items.map((product) => (
                  <li
                    key={product.id}
                    className={`flex h-full items-start gap-3.5 rounded-2xl border p-5 ${box}`}
                  >
                    <IconTile
                      icon={productIcon(product.id)}
                      tone={product.status === "active" ? "brand" : "muted"}
                    />
                    <div className="min-w-0 flex-1">
                      <Link
                        to={product.id === 1 ? "/products/ai-chat" : "/roadmap"}
                        className="text-[15px] font-semibold leading-snug underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                      >
                        {product.capability}
                      </Link>
                      <p className={`mt-1.5 ${TYPE.small} ${muted}`}>{product.summary}</p>
                      <div className="mt-2.5">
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
