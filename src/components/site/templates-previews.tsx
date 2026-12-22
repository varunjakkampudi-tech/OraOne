import type { ReactNode } from "react";
import { BookOpen, CircleCheck, MessageSquare } from "lucide-react";
import type { Link as SiteLink } from "@/content/site/types";
import { solutionPhoto } from "./images";
import { CONTAINER, TYPE } from "./layout";
import { Eyebrow, PrimaryLink, SecondaryLink, Section } from "./templates-primitives";

// Hero and sample-data product previews shared by the landing template and
// the lazily loaded non-landing templates.

/**
 * Image-led hero visual: a real small-business photo with one compact
 * example website-chat card over it. Sample conversation only — the cited
 * source and the saved lead are the whole story, no dashboard density.
 * Exported so the home route hero can use the same visual.
 */
export function HeroVisual() {
  const photo = solutionPhoto("/solutions/small-business");
  return (
    <figure className="relative overflow-hidden rounded-2xl border border-border bg-muted shadow-[0_20px_50px_-24px_rgb(10_14_26/0.25)]">
      {photo && (
        <img
          src={photo.src}
          alt={photo.alt}
          width={960}
          height={640}
          loading="eager"
          fetchPriority="high"
          decoding="async"
          className="block aspect-[16/9] h-auto w-full object-cover object-[center_35%] sm:aspect-[4/3]"
        />
      )}
      {/* Overlay from sm up; on phones the card sits under the photo so it never covers faces. */}
      <figcaption className="border-t border-border bg-background p-3 sm:absolute sm:bottom-4 sm:left-4 sm:w-[340px] sm:rounded-xl sm:border sm:shadow-[0_18px_38px_-22px_rgb(15_23_43/0.35)]">
        <span className="flex items-center gap-2 text-[13px] font-semibold text-foreground">
          <MessageSquare className="size-4 text-primary" aria-hidden="true" />
          Website chat
          <span className="ml-auto rounded-full bg-accent px-2.5 py-1 text-xs font-semibold">
            Sample data
          </span>
        </span>
        <span className="mt-2 block space-y-1.5 text-[13px] leading-snug">
          <span className="ml-auto block w-fit max-w-[88%] rounded-2xl rounded-br-sm bg-primary px-3.5 py-2 text-primary-foreground">
            Do you open on Saturdays?
          </span>
          <span className="block w-fit max-w-[88%] rounded-2xl rounded-bl-sm bg-muted px-3.5 py-2 text-foreground">
            Yes — 9am to 1pm.
            <span className="mt-1 flex items-center gap-1 text-xs font-medium text-muted-foreground">
              <BookOpen className="size-3.5" aria-hidden="true" />
              Source: your FAQ
            </span>
          </span>
          <span className="flex items-center gap-1.5 pt-0.5 font-medium text-foreground">
            <CircleCheck className="size-4 shrink-0 text-primary" aria-hidden="true" />
            Lead saved
          </span>
        </span>
      </figcaption>
    </figure>
  );
}

/** Landing/product hero visual; same photo-led example as the home hero. */
export function ChatDemo() {
  return <HeroVisual />;
}

export function Hero({
  eyebrow,
  title,
  lead,
  primary,
  secondary,
  note,
  visual,
}: {
  eyebrow?: string;
  title: string;
  lead: string;
  primary: SiteLink;
  secondary?: SiteLink | undefined;
  note?: string | undefined;
  visual?: ReactNode;
}) {
  return (
    <section className="selected-hero text-foreground">
      <div className={`${CONTAINER} selected-hero-grid`}>
        <div className="min-w-0">
          {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
          <h1 className="mt-4">
            {title.includes("AI front desk") ? (
              <>
                Your <span className="accent">AI front desk</span> for Indian small businesses.
              </>
            ) : (
              title
            )}
          </h1>
          <p className="lead mt-4 max-w-xl">{lead}</p>
          <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <PrimaryLink link={primary} />
            {secondary && <SecondaryLink link={secondary} />}
          </div>
          {note && (
            <p className="mt-4 max-w-md text-sm leading-relaxed text-muted-foreground">{note}</p>
          )}
        </div>
        <div className="min-w-0">{visual ?? <ChatDemo />}</div>
      </div>
    </section>
  );
}

/** The team view of the same booking conversation shown in the hero: the thread and the captured lead. Example data only. */
export function InboxPreview() {
  const rows = [
    { q: "Can I book a clean and check-up?", status: "Lead", time: "08:52", active: true },
    {
      q: "What are your opening hours on Saturday?",
      status: "Answered",
      time: "09:14",
      active: false,
    },
    { q: "Do you accept new patients?", status: "Answered", time: "Yesterday", active: false },
  ];
  return (
    <figure
      className="overflow-hidden rounded-xl border border-border bg-background shadow-[0_20px_50px_-24px_rgb(10_14_26/0.25)]"
      aria-label="Example team inbox showing the booking conversation and the captured lead"
    >
      <div className="grid md:grid-cols-2 lg:grid-cols-12">
        <ul className="border-b border-border md:border-b-0 md:border-r lg:col-span-4">
          <li className="flex items-center justify-between gap-2 px-4 py-3">
            <span className="text-[13px] font-semibold text-foreground">Conversations</span>
            <span className="rounded-full bg-accent px-2.5 py-1 text-xs font-semibold uppercase tracking-wide text-foreground/80">
              Sample data
            </span>
          </li>
          {rows.map((row) => (
            <li
              key={row.q}
              className={`border-t border-border px-4 py-3 ${row.active ? "bg-primary/5" : ""}`}
            >
              <p className={`${TYPE.body} font-medium text-foreground`}>{row.q}</p>
              <div className="mt-1 flex items-center justify-between text-xs text-muted-foreground">
                <span>{row.status}</span>
                <span>{row.time}</span>
              </div>
            </li>
          ))}
        </ul>
        <div className="hidden flex-col gap-2.5 p-4 lg:col-span-5 lg:flex">
          <p className="text-[13px] font-semibold text-foreground">Clinic website chat</p>
          <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-3 py-2 text-sm text-primary-foreground">
            Can I book a clean and check-up?
          </p>
          <p className="max-w-[85%] rounded-2xl rounded-bl-sm bg-muted px-3 py-2 text-sm text-foreground">
            I can take your name, phone number and a preferred time.
          </p>
          <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-3 py-2 text-sm text-primary-foreground">
            This is Visitor A. Call me on 555 0100 on Saturday morning.
          </p>
          <p className="max-w-[85%] rounded-2xl rounded-bl-sm bg-muted px-3 py-2 text-sm text-foreground">
            Thanks, Visitor A. The team will confirm your Saturday appointment.
          </p>
        </div>
        <aside className="border-t border-border p-4 md:border-l md:border-t-0 lg:col-span-3">
          <p className="text-[13px] font-semibold text-foreground">Captured lead</p>
          <dl className="mt-3 grid grid-cols-3 gap-3 text-[13px] md:grid-cols-1">
            <div>
              <dt className="text-muted-foreground">Name</dt>
              <dd className="font-medium text-foreground">Visitor A</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Phone</dt>
              <dd className="font-medium text-foreground">555 0100</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Preferred time</dt>
              <dd className="font-medium text-foreground">Saturday morning</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Status</dt>
              <dd className="mt-1">
                <span className="rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-semibold text-foreground ring-1 ring-inset ring-primary/30">
                  Awaiting team confirmation
                </span>
              </dd>
            </div>
          </dl>
        </aside>
      </div>
    </figure>
  );
}

export function Showcase() {
  return (
    <Section
      eyebrow="Team inbox"
      title="From the chat to the team inbox"
      lead="The same example conversation, from your team's side: every chat and captured lead in one place. Sample data — not a real customer."
    >
      <InboxPreview />
    </Section>
  );
}
