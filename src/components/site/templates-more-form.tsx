import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTurnstile } from "@/components/oraone/use-turnstile";
import { submitContact } from "@/lib/api/contact";
import { messageOf } from "@/lib/api/client";
import type { FormPage } from "@/content/site/types";
import {
  CONTAINER,
  CONTACT_EMAIL,
  PRIMARY_CTA,
  PRIVACY_EMAIL,
  SECURITY_EMAIL,
  SUPPORT_EMAIL,
  TYPE,
} from "./layout";
import { Eyebrow, PrimaryLink, Section } from "./templates-primitives";
import { ChatDemo, InboxPreview } from "./templates-previews";

// Contact / demo-request form page template. Only imported by
// templates-more.tsx, so it stays in the lazily loaded non-landing chunk.

export function FormTemplate({ page }: { page: FormPage }) {
  const [sending, setSending] = useState(false);
  const [sentTo, setSentTo] = useState("");
  const [formError, setFormError] = useState("");
  const turnstile = useTurnstile(page.submitType === "demo" ? "demo-request" : "contact");
  const label: Record<FormPage["fields"][number], string> = {
    name: "Full name",
    email: "Work email",
    company: "Company (optional)",
    message: page.messageLabel,
  };
  const mailboxes = [
    { label: "General and pricing", email: CONTACT_EMAIL },
    { label: "Support", email: SUPPORT_EMAIL },
    { label: "Privacy", email: PRIVACY_EMAIL },
    { label: "Security", email: SECURITY_EMAIL },
  ];
  return (
    <>
      <div className={`${CONTAINER} grid gap-8 py-10 md:py-14 lg:grid-cols-12`}>
        <div className="min-w-0 lg:col-span-5">
          <Eyebrow>{page.eyebrow}</Eyebrow>
          <h1 className={`mt-5 ${TYPE.display}`}>{page.title.split(" | ")[0]}</h1>
          <p className={`mt-6 ${TYPE.lead} text-muted-foreground`}>{page.lead}</p>
          <p
            role="note"
            className={`mt-6 rounded-xl border border-primary/20 bg-primary/[0.04] p-4 ${TYPE.small}`}
          >
            {page.notice}
          </p>
          {page.sample ? (
            <div className="mt-8 grid gap-3">
              <PrimaryLink link={PRIMARY_CTA} />
              <p className={`${TYPE.body} text-muted-foreground`}>
                Or open the sample workspace to click through the inbox and leads with example data.
                It is not a live account and holds no real customer information.
              </p>
              <p>
                <Link
                  to="/app"
                  className="inline-flex min-h-11 items-center gap-2 font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  Open sample workspace (example data)
                  <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
              </p>
            </div>
          ) : (
            <div className="mt-8">
              <h2 className={`${TYPE.cardTitle}`}>Email us directly</h2>
              <ul className="mt-3 grid gap-2">
                {mailboxes.map((box) => (
                  <li key={box.label} className={`flex flex-wrap gap-x-3 ${TYPE.lead}`}>
                    <span className="text-muted-foreground">{box.label}:</span>
                    <a
                      href={`mailto:${box.email}`}
                      className="font-medium underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      {box.email}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        <form
          className="grid min-w-0 gap-5 self-start rounded-2xl border border-border bg-background p-5 shadow-[0_20px_50px_-28px_rgb(10_14_26/0.25)] md:p-8 lg:col-span-6 lg:col-start-7"
          onSubmit={async (event) => {
            event.preventDefault();
            setFormError("");
            setSentTo("");
            if (turnstile.guardMessage) {
              setFormError(turnstile.guardMessage);
              return;
            }
            const form = event.currentTarget;
            const data = new FormData(form);
            const email = String(data.get("email") ?? "").trim();
            const message = String(data.get("message") ?? "").trim();
            setSending(true);
            try {
              await submitContact({
                name: String(data.get("name") ?? "").trim(),
                email,
                ...(String(data.get("company") ?? "").trim()
                  ? { company: String(data.get("company")).trim() }
                  : {}),
                message: page.path === "/help/contact" ? `Support request:\n\n${message}` : message,
                type: page.submitType,
                ...(turnstile.token ? { turnstile_token: turnstile.token } : {}),
              });
              form.reset();
              setSentTo(email);
              turnstile.reset();
            } catch (err) {
              turnstile.reset();
              setFormError(
                messageOf(
                  err,
                  "Your message couldn't be sent right now. Please try again, or email us directly.",
                ),
              );
            } finally {
              setSending(false);
            }
          }}
        >
          {page.fields.map((field) => {
            const id = `field-${field}`;
            const required = field !== "company";
            const common = {
              id,
              name: field,
              required,
              autoComplete:
                field === "name"
                  ? "name"
                  : field === "email"
                    ? "email"
                    : field === "company"
                      ? "organization"
                      : undefined,
              className:
                "min-w-0 rounded-lg border border-input bg-background px-3.5 py-2.5 text-base placeholder:text-muted-foreground focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
            };
            return (
              <div key={field} className="grid gap-2">
                <label htmlFor={id} className="text-sm font-medium">
                  {label[field]}
                  {required && <span className="text-muted-foreground"> (required)</span>}
                </label>
                {field === "message" ? (
                  <textarea {...common} rows={5} />
                ) : (
                  <input {...common} type={field === "email" ? "email" : "text"} />
                )}
              </div>
            );
          })}
          {turnstile.element}
          {formError && (
            <p
              role="alert"
              className={`rounded-lg border border-destructive/40 bg-destructive/5 p-4 ${TYPE.small} text-destructive`}
            >
              {formError} You can also email{" "}
              <a
                href={`mailto:${CONTACT_EMAIL}`}
                className="font-medium underline underline-offset-4"
              >
                {CONTACT_EMAIL}
              </a>{" "}
              directly.
            </p>
          )}
          <Button
            type="submit"
            size="lg"
            disabled={sending}
            className={`h-11 justify-self-start rounded-lg px-5 ${TYPE.small} font-medium shadow-none`}
          >
            {sending ? "Sending…" : page.submitLabel}
            <ArrowRight aria-hidden="true" />
          </Button>
          {sentTo && (
            <p
              role="status"
              className={`rounded-lg border border-border bg-muted/40 p-4 ${TYPE.small}`}
            >
              Message received. We will reply to {sentTo}. If you do not hear back, email{" "}
              {CONTACT_EMAIL} directly.
            </p>
          )}
        </form>
      </div>
      {page.sample && (
        <Section
          eyebrow="Sample data"
          title="What the sample shows"
          lead="An example clinic conversation and the lead it captures, exactly as your team would see them in the inbox. Names, numbers and times are made up for the sample."
          muted
        >
          <div className="grid items-start gap-5 lg:grid-cols-2">
            <ChatDemo />
            <InboxPreview />
          </div>
        </Section>
      )}
    </>
  );
}
