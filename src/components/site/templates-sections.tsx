import { Link } from "@tanstack/react-router";
import { PORTFOLIO } from "@/content/site/portfolio";
import type { Capability, Faq, Step, UseCase } from "@/content/site/types";
import { CONTAINER, SECTION_Y, TYPE } from "./layout";
import { capabilityIcon, productIcon, stepIcon } from "./icons";
import { IconTile } from "./IconTile";
import { Eyebrow, StatusBadge } from "./templates-primitives";

// Shared content sections (grids, steps, FAQs, roadmap) used by both the
// landing template and the lazily loaded non-landing templates.

export function CapabilityGrid({ items }: { items: Capability[] }) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <li
          key={item.title}
          className="flex flex-col gap-4 rounded-xl border border-border bg-background p-5 transition-colors hover:border-primary/30"
        >
          <div className="flex items-start justify-between gap-3">
            <IconTile icon={capabilityIcon(item.title)} />
            <StatusBadge status={item.status} />
          </div>
          <h3 className={`${TYPE.cardTitle}`}>{item.title}</h3>
          <p className={`${TYPE.small} text-muted-foreground`}>{item.text}</p>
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
          className="relative flex flex-col gap-4 rounded-xl border border-border bg-background p-5"
        >
          <div className="flex items-center gap-3">
            <IconTile icon={stepIcon(index)} tone="muted" />
            <span className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
              Step {index + 1}
            </span>
          </div>
          <h3 className={`${TYPE.subTitle}`}>{step.title}</h3>
          <p className={`${TYPE.lead} text-muted-foreground`}>{step.text}</p>
        </li>
      ))}
    </ol>
  );
}

export function UseCaseGrid({ items }: { items: UseCase[] }) {
  return (
    <ul className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => {
        return (
          <li
            key={item.industry}
            className="flex flex-col rounded-xl border border-border bg-background p-5 md:last:col-span-2 lg:last:col-span-1"
          >
            <div className="flex flex-1 flex-col gap-3">
              <p className="text-sm font-semibold uppercase tracking-wide text-primary">
                {item.industry}
              </p>
              <h3 className={`${TYPE.subTitle}`}>{item.problem}</h3>
              <p className={`${TYPE.lead} text-muted-foreground`}>
                <span className="font-medium text-foreground">The assistant </span>
                {item.assistant}
              </p>
              <p className={`${TYPE.lead} text-muted-foreground`}>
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
          <p className={`max-w-2xl pb-4 ${TYPE.small} text-muted-foreground`}>{item.a}</p>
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
      note: "Planned, in no promised order and with no dates. WhatsApp and voice need setup and testing first; Telugu is experimental in the beta.",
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
          <h2 id={`${id}-heading`} className={`mt-3 ${TYPE.sectionTitle}`}>
            What works today — and what is only planned
          </h2>
          <p className={`mt-4 ${TYPE.lead} ${muted}`}>
            We would rather label things honestly than sell you a roadmap. Anything not yet
            available says so.
          </p>
        </div>
        <div className="mt-10 grid gap-10">
          {groups.map((group) => (
            <div key={group.title}>
              <h3 className={`${TYPE.cardTitle}`}>{group.title}</h3>
              <p className={`mt-1 max-w-2xl ${TYPE.body} ${muted}`}>{group.note}</p>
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
                      <p className={`mt-1 ${TYPE.small} ${muted}`}>{product.summary}</p>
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
