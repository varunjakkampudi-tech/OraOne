import type { ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowRight, CircleCheck, Clock, Hammer, Sparkles, Waypoints } from "lucide-react";
import { Button } from "@/components/ui/button";
import { STATUS_LABEL } from "@/content/site/navigation";
import type { Link as SiteLink, Status } from "@/content/site/types";
import { CONTAINER, SECONDARY_CTA, SECTION_Y, TYPE } from "./layout";

// Shared primitives for every public page template. Kept in their own module
// so the landing template (templates.tsx) and the lazily loaded non-landing
// templates (templates-more.tsx) can both use them without importing each
// other. Every page uses the same container, spacing, type scale and status
// labels, so the public site reads as one product.

const STATUS_ICON: Record<Status, typeof CircleCheck> = {
  available: CircleCheck,
  active: Hammer,
  beta: Sparkles,
  "in-development": Hammer,
  planned: Clock,
  vision: Waypoints,
};

const STATUS_STYLE: Record<Status, string> = {
  available: "bg-primary/10 text-primary ring-primary/25",
  active: "bg-primary/10 text-primary ring-primary/25",
  beta: "bg-primary/10 text-primary ring-primary/25",
  "in-development": "bg-marigold-soft text-marigold-ink ring-marigold/30",
  planned: "bg-marigold-soft text-marigold-ink ring-marigold/30",
  vision: "bg-background text-muted-foreground ring-border ring-dashed",
};

// Short public labels (Stitch): one clear status per card, no repeated
// free-beta wording in every chip.
const PUBLIC_STATUS_LABEL: Record<Status, string> = {
  available: "Live today",
  active: "Live today",
  beta: "Free beta",
  "in-development": "Coming soon",
  planned: "Coming soon",
  vision: STATUS_LABEL.vision,
};

export function StatusBadge({ status }: { status: Status }) {
  const Icon = STATUS_ICON[status];
  return (
    <span
      className={`inline-flex min-h-6 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold leading-none ring-1 ring-inset ${STATUS_STYLE[status]}`}
    >
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      {PUBLIC_STATUS_LABEL[status]}
    </span>
  );
}

export function Eyebrow({ children }: { children: ReactNode; dark?: boolean }) {
  return (
    <p className="text-[13px] font-semibold uppercase leading-none tracking-[0.08em] text-primary">
      {children}
    </p>
  );
}

export function Section({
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
    <section
      id={id}
      className={`scroll-mt-20 ${SECTION_Y} ${muted ? "border-y border-border bg-muted/30" : ""}`}
    >
      <div className={CONTAINER}>
        {title && (
          <div className="max-w-[42rem]">
            {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
            <h2 className={`mt-3 ${TYPE.sectionTitle}`}>{title}</h2>
            {lead && <p className={`mt-4 ${TYPE.lead} text-muted-foreground`}>{lead}</p>}
          </div>
        )}
        <div className={title ? "mt-8 md:mt-10" : ""}>{children}</div>
      </div>
    </section>
  );
}

export function PrimaryLink({ link }: { link: SiteLink }) {
  return (
    <Button
      asChild
      size="lg"
      className="h-11 flex-1 whitespace-nowrap rounded-xl px-4 text-sm font-semibold leading-none shadow-sm sm:flex-none sm:px-5"
    >
      <Link to={link.to}>
        {link.label}
        <ArrowRight aria-hidden="true" />
      </Link>
    </Button>
  );
}

export function SecondaryLink({ link }: { link: SiteLink; dark?: boolean }) {
  return (
    <Button
      asChild
      variant="outline"
      size="lg"
      className="h-11 flex-1 whitespace-nowrap rounded-xl border-border bg-card px-4 text-sm font-semibold leading-none text-foreground shadow-none hover:border-primary/40 hover:bg-muted/50 sm:flex-none sm:px-5"
    >
      <Link to={link.to}>{link.label}</Link>
    </Button>
  );
}

export function CtaBand({
  title,
  text,
  primary,
}: {
  title: string;
  text: string;
  primary: SiteLink;
}) {
  return (
    <section className="py-10 md:py-14">
      <div className={CONTAINER}>
        <div className="rounded-2xl border border-primary/15 bg-primary/[0.04] p-6 sm:p-8 lg:p-10">
          <div className="flex flex-col items-start justify-between gap-6 lg:flex-row lg:items-center lg:gap-10">
            <div className="max-w-2xl">
              <h2 className={`${TYPE.sectionTitle}`}>{title}</h2>
              <p className={`mt-3 ${TYPE.lead} text-muted-foreground`}>{text}</p>
            </div>
            <div className="flex w-full shrink-0 flex-row gap-2.5 sm:w-auto sm:flex-wrap sm:items-center sm:gap-3">
              <PrimaryLink link={primary} />
              <SecondaryLink link={SECONDARY_CTA} />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
