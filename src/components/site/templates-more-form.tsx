import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTurnstile } from "@/components/oraone/use-turnstile";
import { submitContact } from "@/lib/api/contact";
import { messageOf } from "@/lib/api/client";
import type { FormPage } from "@/content/site/types";
import { CONTAINER, CONTACT_EMAIL, PRIMARY_CTA, TYPE, showEyebrow } from "./layout";
import { PHOTO_SIZES_WIDE, photoSrcSet } from "./images";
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
  return (
    <>
      <div className={`${CONTAINER} grid gap-8 py-10 md:py-14 lg:grid-cols-12 lg:gap-10`}>
        <div className="min-w-0 lg:col-span-5">
          {showEyebrow(page.eyebrow, page.title.split(" | ")[0] ?? "") && (
            <Eyebrow>{page.eyebrow}</Eyebrow>
          )}
          <h1 className={`mt-3 ${TYPE.display}`}>{page.title.split(" | ")[0]}</h1>
          <p className={`mt-4 ${TYPE.lead} text-muted-foreground`}>{page.lead}</p>
          <p
            role="note"
            className={`mt-6 rounded-2xl border border-primary/20 bg-primary/[0.04] p-4 ${TYPE.small}`}
          >
            {page.notice}
          </p>
          {page.sample ? (
            <div className="mt-6 grid gap-3">
              <PrimaryLink link={PRIMARY_CTA} />
              <p className="text-[15px] leading-relaxed text-muted-foreground">
                Or click through the sample inbox and leads (example data, not a live account).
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
            <div className="mt-7">
              <h2 className={`${TYPE.cardTitle}`}>Email us directly</h2>
              <p className="mt-2.5 max-w-md text-[15px] leading-relaxed text-muted-foreground">
                Email{" "}
                <a
                  href={`mailto:${CONTACT_EMAIL}`}
                  className="break-all font-semibold text-foreground underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  {CONTACT_EMAIL}
                </a>{" "}
                for any question — put the topic in the subject.
              </p>
            </div>
          )}
          <img
            src="/media/photos/shop-owner-customer.webp"
            srcSet={photoSrcSet({ src: "/media/photos/shop-owner-customer.webp", width: 960 })}
            sizes={PHOTO_SIZES_WIDE}
            alt="Small shop owner talking with a customer in the shop"
            width={960}
            height={640}
            loading="lazy"
            decoding="async"
            className="mt-7 aspect-[16/9] w-full rounded-2xl border border-border bg-muted object-cover"
          />
        </div>
        <form
          className="grid min-w-0 gap-4 self-start rounded-2xl border border-border bg-card p-5 shadow-[0_20px_50px_-28px_rgb(10_14_26/0.25)] md:p-7 lg:col-span-6 lg:col-start-7"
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
                "min-h-12 min-w-0 rounded-xl border border-input bg-background px-4 py-3 text-base leading-relaxed placeholder:text-muted-foreground focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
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
              className={`rounded-xl border border-destructive/40 bg-destructive/5 p-4 sm:p-5 ${TYPE.small} text-destructive`}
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
            className="h-12 w-full justify-center rounded-xl px-6 text-[15px] font-semibold leading-none shadow-sm sm:w-auto sm:justify-self-start"
          >
            {sending ? "Sending…" : page.submitLabel}
            <ArrowRight aria-hidden="true" />
          </Button>
          {sentTo && (
            <p
              role="status"
              className={`rounded-xl border border-border bg-muted/40 p-4 sm:p-5 ${TYPE.small}`}
            >
              Message received. We will reply to {sentTo}. If you do not hear back, email{" "}
              {CONTACT_EMAIL} directly.
            </p>
          )}
        </form>
      </div>
      {page.sample && (
        <Section
          title="What the sample shows"
          lead="Example clinic conversation and captured lead, as your team would see them. Names, numbers and times are made up."
          muted
        >
          <div className="grid items-start gap-4 lg:grid-cols-2 lg:gap-5">
            <ChatDemo />
            <InboxPreview />
          </div>
        </Section>
      )}
    </>
  );
}
