import type { ReactNode } from "react";
import { BookOpen, CircleCheck, MessageSquare } from "lucide-react";
import type { Link as SiteLink } from "@/content/site/types";
import { CONTAINER, TYPE } from "./layout";
import { Eyebrow, PrimaryLink, SecondaryLink, Section } from "./templates-primitives";

// Hero and sample-data product previews shared by the landing template and
// the lazily loaded non-landing templates.

/** A visitor conversation on a website, with example data. Shows the cited answer and the saved lead. */
export function ChatDemo() {
  const stats = [
    ["Conversations", "128", "Sample"],
    ["Leads captured", "46", "Sample"],
    ["Requests", "23", "Sample"],
    ["Missed", "0", "Handled"],
  ];
  return (
    <div className="relative">
      <figure
        className="selected-panel"
        aria-label="Example OraOne front desk dashboard using sample data"
      >
        <figcaption className="selected-panel-top">
          <span>OraOne · Live today</span>
          <span className="rounded-full bg-accent px-2.5 py-1 text-xs font-semibold">
            Sample data
          </span>
        </figcaption>
        <div className="selected-panel-body">
          <div className="selected-side" aria-hidden="true">
            <span className="active">Overview</span>
            <span>Conversations</span>
            <span>Leads</span>
            <span>Requests</span>
            <span>Website chat</span>
            <span>Knowledge</span>
            <span>Automations</span>
            <span>Settings</span>
          </div>
          <div className="selected-main">
            <div className="selected-stats">
              {stats.map(([a, b, c]) => (
                <div className="selected-stat" key={a}>
                  {a}
                  <b>{b}</b>
                  <small>{c}</small>
                </div>
              ))}
            </div>
            <div className="selected-columns">
              <div className="selected-card">
                <b>Conversations</b>
                {[
                  ["Visitor A", "Saturday hours?", "Lead"],
                  ["Visitor B", "Price list please", "Answered"],
                  ["Visitor C", "Book a visit", "Request"],
                ].map((r) => (
                  <div className="selected-row" key={r[0]}>
                    <span>
                      <b>{r[0]}</b>
                      <br />
                      {r[1]}
                    </span>
                    <span>{r[2]}</span>
                  </div>
                ))}
              </div>
              <div className="selected-card">
                <b>Website chat</b>
                <p className="bubble">Do you open on Saturdays?</p>
                <p className="bubble me">Yes, 9am to 1pm. Source: clinic FAQ.</p>
                <p className="bubble">Please take my details.</p>
                <p className="bubble me">Done — lead saved to your inbox.</p>
              </div>
            </div>
          </div>
        </div>
      </figure>
      <aside className="selected-float" aria-hidden="true">
        <b>New lead captured</b>
        <p>
          Website chat enquiry
          <br />
          Preferred time: Saturday
        </p>
        <span className="rounded-full bg-primary px-3 py-1 text-white">View lead</span>
      </aside>
    </div>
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
    <section className="selected-hero text-foreground">
      <div className={`${CONTAINER} selected-hero-grid`}>
        <div className="min-w-0">
          {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
          <h1 className="mt-5">
            {title.includes("AI front desk") ? (
              <>
                Your <span className="accent">AI front desk</span> for Indian small businesses.
              </>
            ) : (
              title
            )}
          </h1>
          <p className="lead mt-6">{lead}</p>
          <div className="mt-9 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <PrimaryLink link={primary} />
            {secondary && <SecondaryLink link={secondary} />}
          </div>
          {note && (
            <p className="mt-6 max-w-xl text-sm leading-relaxed text-muted-foreground">{note}</p>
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
