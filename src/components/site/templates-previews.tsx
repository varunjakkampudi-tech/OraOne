import type { ReactNode } from "react";
import { BookOpen, CircleCheck, MessageSquare } from "lucide-react";
import type { Link as SiteLink } from "@/content/site/types";
import { CONTAINER, TYPE } from "./layout";
import { Eyebrow, PrimaryLink, SecondaryLink, Section } from "./templates-primitives";

// Hero and sample-data product previews shared by the landing template and
// the lazily loaded non-landing templates.

/** A visitor conversation on a website, with example data. Shows the cited answer and the saved lead. */
export function ChatDemo() {
  return (
    <figure
      className="overflow-hidden rounded-xl border border-border bg-background text-foreground shadow-[0_20px_50px_-24px_rgb(10_14_26/0.25)]"
      aria-label="Example visitor conversation on a clinic website, using sample data"
    >
      <figcaption className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/30 px-5 py-3.5">
        <span className="flex items-center gap-2.5 font-semibold">
          <span className="grid size-8 place-items-center rounded-full bg-primary text-primary-foreground">
            <MessageSquare className="size-4" aria-hidden="true" />
          </span>
          Clinic website chat
        </span>
        <span className="rounded-full bg-accent px-2.5 py-1 text-xs font-semibold uppercase tracking-wide text-foreground/80">
          Sample data
        </span>
      </figcaption>
      <div className={`flex flex-col gap-4 p-5 ${TYPE.body} sm:p-5`}>
        <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-primary-foreground">
          What are your opening hours on Saturday?
        </p>
        <div className="max-w-[90%]">
          <p className="rounded-2xl rounded-bl-sm bg-muted px-4 py-2.5">
            We are open from 9am to 1pm on Saturdays.
          </p>
          <p className="mt-1.5 flex items-center gap-1.5 pl-1 text-sm text-muted-foreground">
            <BookOpen className="size-3.5" aria-hidden="true" />
            Source: clinic FAQ
          </p>
        </div>
        <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-primary-foreground">
          Can I book a clean and check-up?
        </p>
        <p className="max-w-[90%] rounded-2xl rounded-bl-sm bg-muted px-4 py-2.5">
          I can take your name, phone number and a preferred time. The team confirms the booking.
        </p>
        <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-primary-foreground">
          This is Visitor A. Call me on 555 0100 on Saturday morning.
        </p>
        <div className="mt-1 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/30 bg-primary/5 px-4 py-3">
          <span className="flex items-center gap-2 font-medium">
            <CircleCheck className="size-5 text-primary" aria-hidden="true" />
            Lead saved to the team inbox
          </span>
          <span className="rounded-full bg-primary px-2.5 py-0.5 text-xs font-semibold text-primary-foreground">
            New
          </span>
        </div>
      </div>
    </figure>
  );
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
    <section className="border-b border-border bg-background text-foreground">
      <div
        className={`${CONTAINER} grid items-center gap-8 py-12 md:py-16 lg:grid-cols-12 lg:py-16`}
      >
        <div className="min-w-0 lg:col-span-6">
          {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
          <h1 className={`mt-5 ${TYPE.display}`}>{title}</h1>
          <p className={`mt-6 max-w-xl ${TYPE.lead} text-muted-foreground`}>{lead}</p>
          <div className="mt-9 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <PrimaryLink link={primary} />
            {secondary && <SecondaryLink link={secondary} />}
          </div>
          {note && (
            <p className="mt-6 max-w-xl text-sm leading-relaxed text-muted-foreground">{note}</p>
          )}
        </div>
        <div className="min-w-0 lg:col-span-6">{visual ?? <ChatDemo />}</div>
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
          <li className="flex items-center justify-between gap-2 px-5 py-4">
            <span className="text-sm font-semibold text-foreground">Conversations</span>
            <span className="rounded-full bg-accent px-2.5 py-1 text-xs font-semibold uppercase tracking-wide text-foreground/80">
              Sample data
            </span>
          </li>
          {rows.map((row) => (
            <li
              key={row.q}
              className={`border-t border-border px-5 py-4 ${row.active ? "bg-primary/5" : ""}`}
            >
              <p className={`${TYPE.body} font-medium text-foreground`}>{row.q}</p>
              <div className="mt-1 flex items-center justify-between text-xs text-muted-foreground">
                <span>{row.status}</span>
                <span>{row.time}</span>
              </div>
            </li>
          ))}
        </ul>
        <div className="hidden flex-col gap-3 p-5 lg:col-span-5 lg:flex">
          <p className="text-sm font-semibold text-foreground">Clinic website chat</p>
          <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-base text-primary-foreground">
            Can I book a clean and check-up?
          </p>
          <p className="max-w-[85%] rounded-2xl rounded-bl-sm bg-muted px-4 py-2.5 text-base text-foreground">
            I can take your name, phone number and a preferred time.
          </p>
          <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-base text-primary-foreground">
            This is Visitor A. Call me on 555 0100 on Saturday morning.
          </p>
          <p className="max-w-[85%] rounded-2xl rounded-bl-sm bg-muted px-4 py-2.5 text-base text-foreground">
            Thanks, Visitor A. The team will confirm your Saturday appointment.
          </p>
        </div>
        <aside className="border-t border-border p-5 md:border-l md:border-t-0 lg:col-span-3">
          <p className="text-sm font-semibold text-foreground">Captured lead</p>
          <dl className="mt-4 grid gap-3 text-sm">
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
