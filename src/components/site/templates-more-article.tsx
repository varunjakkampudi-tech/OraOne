import type { ArticlePage } from "@/content/site/types";
import {
  CONTAINER,
  CONTACT_EMAIL,
  PRIMARY_CTA,
  PRIVACY_EMAIL,
  SECONDARY_CTA,
  TYPE,
  showEyebrow,
} from "./layout";
import { Eyebrow, PrimaryLink, SecondaryLink } from "./templates-primitives";
import { LANDING_PHOTOS, PHOTO_SIZES_WIDE, photoSrcSet } from "./images";

// Article (long-form / legal draft) page template. Only imported by
// templates-more.tsx, so it stays in the lazily loaded non-landing chunk.

export function ArticleTemplate({ page }: { page: ArticlePage }) {
  return (
    <>
      <div className="border-b border-border bg-card">
        <div className={`${CONTAINER} py-10 md:py-14`}>
          <div className="max-w-3xl">
            {showEyebrow(page.eyebrow, page.title.split(" | ")[0] ?? "") && (
              <Eyebrow>{page.eyebrow}</Eyebrow>
            )}
            <h1 className={`mt-3 ${TYPE.pageTitle}`}>{page.title.split(" | ")[0]}</h1>
            <p className={`mt-4 ${TYPE.lead} text-muted-foreground`}>{page.lead}</p>
            <p className="mt-4 text-[13px] leading-snug text-muted-foreground">
              {page.draft ? "Draft. Last revised " : "Page last reviewed "}
              {page.updated}
            </p>
          </div>
        </div>
      </div>
      <div className={`${CONTAINER} grid gap-8 py-10 md:py-14 lg:grid-cols-12 lg:gap-10`}>
        <div className="min-w-0 max-w-[42rem] lg:col-span-8">
          {page.draft && (
            <div
              role="note"
              className={`mb-8 rounded-2xl border border-primary/25 bg-primary/[0.04] p-5 ${TYPE.small}`}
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
            <p className="mb-8 border-l-2 border-primary pl-5 text-[22px] font-semibold leading-snug tracking-[-0.02em] text-foreground sm:pl-6 sm:text-2xl">
              {page.pullquote}
            </p>
          )}
          <div className="grid gap-7">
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
                    className={`mt-4 grid list-disc gap-2.5 pl-6 ${TYPE.body} text-foreground/85 marker:text-primary`}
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
          <div className="overflow-hidden rounded-2xl border border-border bg-card lg:sticky lg:top-24">
            {!page.draft && (
              <img
                src={LANDING_PHOTOS.cafe.src}
                srcSet={photoSrcSet(LANDING_PHOTOS.cafe)}
                sizes={PHOTO_SIZES_WIDE}
                alt={LANDING_PHOTOS.cafe.alt}
                width={LANDING_PHOTOS.cafe.width}
                height={LANDING_PHOTOS.cafe.height}
                loading="lazy"
                decoding="async"
                className="aspect-[16/9] w-full bg-muted object-cover"
              />
            )}
            <div className="grid gap-4 p-5 sm:p-6">
              {page.draft ? (
                <div>
                  <p className={`${TYPE.cardTitle} text-foreground`}>Questions about this draft</p>
                  <p className="mt-2.5 text-[15px] leading-relaxed text-foreground/85">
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
                  <p className="mt-2 text-[15px] leading-relaxed text-foreground/85">
                    Website chat in free beta. Sign up free with your documents, or view the sample
                    demo (example data only).
                  </p>
                  <div className="mt-4 flex flex-row gap-2.5">
                    <PrimaryLink link={PRIMARY_CTA} />
                    <SecondaryLink link={SECONDARY_CTA} />
                  </div>
                </div>
              )}
            </div>
          </div>
        </aside>
      </div>
    </>
  );
}
