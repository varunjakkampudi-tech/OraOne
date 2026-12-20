import { lazy, Suspense } from "react";
import { BookOpen, MessageSquare, Users, Zap } from "lucide-react";
import { PageSkeleton } from "@/components/oraone/loading";
import type { Capability, LandingPage, SitePage } from "@/content/site/types";
import { SiteLayout } from "./SiteLayout";
import { TYPE } from "./layout";
import { CtaBand, Section, StatusBadge } from "./templates-primitives";
import { CapabilityGrid, Faqs, ProductFamily, Steps, UseCaseGrid } from "./templates-sections";
import { ChatDemo, Hero, Showcase } from "./templates-previews";

// One template per page kind. Shared primitives, sections and previews live
// in templates-primitives.tsx, templates-sections.tsx and
// templates-previews.tsx so the lazily loaded non-landing templates can use
// them without a circular import back into this module; they are re-exported
// here so existing imports from "./templates" keep working.
export {
  CtaBand,
  Eyebrow,
  PrimaryLink,
  SecondaryLink,
  Section,
  StatusBadge,
} from "./templates-primitives";
export { CapabilityGrid, Faqs, ProductFamily, Steps, UseCaseGrid } from "./templates-sections";
export { ChatDemo, Hero, InboxPreview, Showcase } from "./templates-previews";

const FEATURE_TITLES = new Set([
  "Website chat",
  "Answers from your documents",
  "Team inbox and leads",
]);

/** Compact, real-looking interface previews for the feature cards. Example data only. */
function FeaturePreview({ title }: { title: string }) {
  if (title === "Website chat") {
    return (
      <div className="flex h-full flex-col justify-between gap-4 p-5" aria-hidden="true">
        <div className="space-y-3">
          <p className="text-sm font-semibold text-foreground">Clinic website chat</p>
          <p className="max-w-[85%] rounded-2xl rounded-bl-sm bg-muted px-3 py-2 text-sm text-foreground">
            Do you open on Saturdays?
          </p>
          <div className="max-w-[90%]">
            <p className="rounded-2xl rounded-bl-sm bg-primary px-3 py-2 text-sm text-primary-foreground">
              Yes, from 9am to 1pm.
            </p>
            <p className="mt-1 pl-1 text-xs text-muted-foreground">
              Source: Clinic information.pdf
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 rounded-full border border-border px-3 py-1.5">
          <span className="flex-1 text-sm text-muted-foreground">Type a message</span>
          <span className="size-6 rounded-full bg-primary" />
        </div>
      </div>
    );
  }
  if (title === "Answers from your documents") {
    const files = [
      ["Clinic information.pdf", "Indexed"],
      ["Treatments and prices.docx", "Indexed"],
      ["FAQ.txt", "Processing"],
    ];
    return (
      <div className="flex h-full flex-col gap-3 p-5" aria-hidden="true">
        <div className="flex items-center justify-between">
          <p className="text-sm font-semibold text-foreground">Knowledge</p>
          <span className="rounded-md border border-border px-2 py-0.5 text-xs text-muted-foreground">
            3 files
          </span>
        </div>
        <ul className="grid gap-2">
          {files.map(([name, state]) => (
            <li
              key={name}
              className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2 text-sm"
            >
              <span className="truncate text-foreground">{name}</span>
              <span className="shrink-0 text-xs text-muted-foreground">{state}</span>
            </li>
          ))}
        </ul>
        <p className="mt-auto rounded-lg bg-muted px-3 py-2 text-xs text-foreground/85">
          Answers cite the file they came from.
        </p>
      </div>
    );
  }
  if (title === "Team inbox and leads") {
    const rows = [
      ["Visitor A", "Lead: Saturday morning", "New", "10:24"],
      ["Visitor B", "Do you accept new patients?", "Answered", "Yesterday"],
      ["Visitor C", "Opening hours on Saturdays", "Answered", "Yesterday"],
      ["Visitor D", "Is there parking at the clinic?", "Answered", "Mon"],
    ];
    return (
      <div className="flex h-full flex-col gap-3 p-5" aria-hidden="true">
        <p className="text-sm font-semibold text-foreground">Inbox</p>
        <ul className="grid gap-2">
          {rows.map(([name, text, status, time], index) => (
            <li
              key={name}
              className={`flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2 text-sm ${index === 0 ? "bg-primary/5" : ""}`}
            >
              <span className="min-w-0">
                <span className="block font-medium text-foreground">{name}</span>
                <span className="block truncate text-muted-foreground">{text}</span>
              </span>
              <span className="flex shrink-0 flex-col items-end gap-1 text-xs text-muted-foreground">
                <span
                  className={`rounded-full px-2 py-0.5 ${status === "New" ? "bg-primary/10 text-foreground ring-1 ring-inset ring-primary/30" : "bg-muted text-foreground"}`}
                >
                  {status}
                </span>
                {time}
              </span>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return null;
}

function FeatureRows({ items }: { items: Capability[] }) {
  return (
    <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <li
          key={item.title}
          className="flex min-w-0 flex-col gap-5 rounded-xl border border-border bg-background p-5 sm:last:col-span-2 lg:last:col-span-1"
        >
          <div className="overflow-hidden rounded-lg border border-border bg-muted/30">
            <FeaturePreview title={item.title} />
          </div>
          <div>
            <StatusBadge status={item.status} />
            <h3 className={`mt-3 ${TYPE.subTitle}`}>{item.title}</h3>
            <p className={`mt-2 ${TYPE.lead} text-foreground/80`}>{item.text}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}

function LandingTemplate({ page }: { page: LandingPage }) {
  const featured = page.capabilities.filter((c) => FEATURE_TITLES.has(c.title));
  const rest = page.capabilities.filter((c) => !FEATURE_TITLES.has(c.title));
  return (
    <>
      <Hero
        eyebrow={page.eyebrow}
        title={page.hero.title}
        lead={page.hero.lead}
        primary={page.hero.primary}
        secondary={page.hero.secondary}
        note={page.hero.note}
        visual={<ChatDemo />}
      />
      <Section
        eyebrow="What it does today"
        title="Answers from your documents. Leads in your inbox."
        lead="One focused product, working today in free beta — not a bundle of promises. Each capability below carries its real status."
        muted
      >
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            {
              icon: Zap,
              title: "Answered straight away",
              text: "Visitors get an answer from your content as soon as they ask, at any hour.",
            },
            {
              icon: BookOpen,
              title: "Grounded, with sources",
              text: "Replies cite the document they came from, and say so when your documents do not cover a question.",
            },
            {
              icon: Users,
              title: "Leads captured in the chat",
              text: "Name, contact details and what they need — collected while the visitor is still on the page.",
            },
            {
              icon: MessageSquare,
              title: "One team inbox",
              text: "Every conversation and enquiry with its history, so nothing depends on one person's phone.",
            },
          ].map((item) => (
            <li
              key={item.title}
              className="flex flex-col gap-3 rounded-xl border border-border bg-background p-5"
            >
              <span className="flex size-10 items-center justify-center rounded-lg bg-primary/10 text-primary ring-1 ring-inset ring-primary/15">
                <item.icon className="size-5" aria-hidden="true" />
              </span>
              <h3 className={`${TYPE.cardTitle}`}>{item.title}</h3>
              <p className={`${TYPE.body} text-muted-foreground`}>{item.text}</p>
            </li>
          ))}
        </ul>
      </Section>
      {page.steps.length > 0 && (
        <Section
          eyebrow="How it works"
          title="Live on your site in three steps"
          lead="No developer needed for the standard setup — one line of code. Test everything before you publish."
        >
          <Steps steps={page.steps} />
        </Section>
      )}
      {featured.length > 0 && (
        <Section
          eyebrow="The product"
          title="Built around the questions customers actually ask"
          lead="The three parts that work together today: the chat on your site, answers from your documents, and the inbox behind them."
          muted
        >
          <FeatureRows items={featured} />
          {rest.length > 0 && (
            <div className="mt-6">
              <CapabilityGrid items={rest} />
            </div>
          )}
        </Section>
      )}
      {page.showcase && <Showcase />}
      {page.useCases.length > 0 && (
        <Section
          eyebrow="Examples"
          title="Where it helps"
          lead="Illustrative examples of how a business might use an assistant. They describe the intended workflow, not real customers or results."
          muted
        >
          <UseCaseGrid items={page.useCases.slice(0, 3)} />
        </Section>
      )}
      <ProductFamily />
      {page.faqs.length > 0 && (
        <Section eyebrow="FAQ" title="Common questions">
          <div className="max-w-3xl">
            <Faqs items={page.faqs} />
          </div>
        </Section>
      )}
      <CtaBand title={page.cta.title} text={page.cta.text} primary={page.cta.primary} />
    </>
  );
}

// Every non-landing kind lives in templates-more.tsx, loaded on demand so the
// landing page does not pay for pricing/docs/article/form templates.
const MoreTemplate = lazy(() =>
  import("./templates-more").then((m) => ({ default: m.MoreTemplate })),
);

/** Renders any public page from its content record. */
export function SiteTemplate({ page }: { page: SitePage }) {
  const body =
    page.kind === "landing" ? (
      <LandingTemplate page={page} />
    ) : (
      <Suspense fallback={<PageSkeleton />}>
        <MoreTemplate page={page} />
      </Suspense>
    );
  return <SiteLayout>{body}</SiteLayout>;
}
