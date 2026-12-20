import type { ArticlePage } from "@/content/site/types";
import {
  CONTAINER,
  CONTACT_EMAIL,
  PRIMARY_CTA,
  PRIVACY_EMAIL,
  SECONDARY_CTA,
  TYPE,
} from "./layout";
import { Eyebrow, PrimaryLink, SecondaryLink } from "./templates-primitives";

// Article (long-form / legal draft) page template. Only imported by
// templates-more.tsx, so it stays in the lazily loaded non-landing chunk.

export function ArticleTemplate({ page }: { page: ArticlePage }) {
  return (
    <>
      <div className="border-b border-border bg-background">
        <div className={`${CONTAINER} py-10 md:py-14`}>
          <div className="max-w-3xl">
            <Eyebrow>{page.eyebrow}</Eyebrow>
            <h1 className={`mt-5 ${TYPE.pageTitle}`}>{page.title.split(" | ")[0]}</h1>
            <p className={`mt-5 ${TYPE.lead} text-muted-foreground`}>{page.lead}</p>
            <p className="mt-4 text-sm text-muted-foreground">
              {page.draft ? "Draft. Last revised " : "Page last reviewed "}
              {page.updated}
            </p>
          </div>
        </div>
      </div>
      <div className={`${CONTAINER} grid gap-8 py-10 md:py-14 lg:grid-cols-12`}>
        <div className="min-w-0 max-w-[42rem] lg:col-span-8">
          {page.draft && (
            <div
              role="note"
              className={`mb-10 rounded-xl border border-primary/25 bg-primary/[0.04] p-5 ${TYPE.small}`}
            >
              <p className="font-semibold">Draft — pending approval.</p>
              <p className="mt-1 text-foreground/85">
                This page is a working draft. It has not been legally reviewed or approved, and it
                is not final terms. Questions about it:{" "}
                <a
                  className="font-medium underline underline-offset-4"
                  href={`mailto:${CONTACT_EMAIL}`}
                >
                  {CONTACT_EMAIL}
                </a>
                .
              </p>
            </div>
          )}
          {page.pullquote && (
            <p className="mb-12 border-l-2 border-primary pl-6 text-2xl font-semibold leading-snug tracking-[-0.02em] text-foreground">
              {page.pullquote}
            </p>
          )}
          <div className="grid gap-10">
            {page.sections.map((section) => (
              <section key={section.heading}>
                <h2 className={`${TYPE.subTitle}`}>{section.heading}</h2>
                {section.body.map((p) => (
                  <p key={p} className={`mt-3 ${TYPE.body} text-foreground/85`}>
                    {p}
                  </p>
                ))}
                {section.list && (
                  <ul
                    className={`mt-4 grid list-disc gap-2 pl-6 ${TYPE.body} text-foreground/85 marker:text-primary`}
                  >
                    {section.list.map((item) => (
                      <li key={item} className="min-w-0">
                        {item}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
          </div>
        </div>
        <aside className="lg:col-span-4">
          <div className="grid gap-5 rounded-xl border border-border bg-background p-5 lg:sticky lg:top-24">
            {page.draft ? (
              <div>
                <p className={`${TYPE.cardTitle} text-foreground`}>Questions about this draft</p>
                <p className={`mt-2 ${TYPE.body} text-foreground/85`}>
                  Email{" "}
                  <a
                    className="font-medium underline underline-offset-4"
                    href={`mailto:${CONTACT_EMAIL}`}
                  >
                    {CONTACT_EMAIL}
                  </a>{" "}
                  for general questions, or{" "}
                  <a
                    className="font-medium underline underline-offset-4"
                    href={`mailto:${PRIVACY_EMAIL}`}
                  >
                    {PRIVACY_EMAIL}
                  </a>{" "}
                  for privacy questions.
                </p>
              </div>
            ) : (
              <div>
                <p className={`${TYPE.cardTitle} text-foreground`}>See what works today</p>
                <p className={`mt-2 ${TYPE.body} text-foreground/85`}>
                  The website chat assistant is in free beta. Sign-up is closed until legal
                  approval, so request access — or view the sample demo first, which uses example
                  data only.
                </p>
                <div className="mt-4 flex flex-col gap-3">
                  <PrimaryLink link={PRIMARY_CTA} />
                  <SecondaryLink link={SECONDARY_CTA} />
                </div>
              </div>
            )}
          </div>
        </aside>
      </div>
    </>
  );
}
