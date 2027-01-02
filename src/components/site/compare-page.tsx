import { CheckCircle2 } from "lucide-react";
import { COMPARE_FAQS, COMPARE_ROWS, SWITCHING_CHECKLIST } from "@/content/site/compare";
import { CONTAINER, PRIMARY_CTA, TYPE } from "./layout";
import { SiteLayout } from "./SiteLayout";
import { CtaBand, Eyebrow, PrimaryLink, Section, SecondaryLink } from "./templates-primitives";
import { Faqs } from "./templates-sections";
import { PHOTO_SIZES_HALF, photoSrcSet } from "./images";

export function ComparePage() {
  return (
    <SiteLayout>
      <section className="py-10 md:py-14">
        <div className={`${CONTAINER} grid items-center gap-6 md:grid-cols-2 md:gap-10`}>
          <div className="max-w-3xl">
            <Eyebrow>Compare AI chat tools</Eyebrow>
            <h1 className={`mt-4 ${TYPE.pageTitle}`}>OraOne vs other AI chat and WhatsApp tools</h1>
            <p className={`mt-4 ${TYPE.lead} text-muted-foreground`}>
              For Indian small businesses and startups: a focused AI front desk for website
              enquiries today — not a full helpdesk, agent builder or WhatsApp platform yet.
            </p>
            <div className="mt-6 flex flex-row gap-2.5 sm:flex-wrap sm:gap-3">
              <PrimaryLink link={PRIMARY_CTA} />
              <SecondaryLink link={{ label: "View features", to: "/features" }} />
            </div>
          </div>
          <img
            src="/media/photos/retail-counter.webp"
            srcSet={photoSrcSet({ src: "/media/photos/retail-counter.webp", width: 960 })}
            sizes={PHOTO_SIZES_HALF}
            alt="Retail assistant helping a customer at the shop counter"
            width={960}
            height={640}
            loading="eager"
            fetchPriority="high"
            decoding="async"
            className="aspect-[16/9] w-full rounded-2xl border border-border bg-muted object-cover md:aspect-[4/3]"
          />
        </div>
      </section>

      <Section
        eyebrow="Comparison"
        title="Choose by the job, not by the longest feature list"
        lead="Plans change often, so this compares fit and pricing model — not prices that may go stale."
        muted
      >
        <p className="mb-3 text-[13px] font-medium leading-snug text-muted-foreground lg:hidden">
          Swipe sideways to see every column.
        </p>
        <div className="overflow-x-auto rounded-2xl border border-border bg-card">
          <table className="min-w-[920px] w-full border-collapse text-left">
            <caption className="sr-only">
              Comparison of OraOne with AI helpdesk, live chat, agent builder, WhatsApp and
              enterprise conversational AI tools
            </caption>
            <thead>
              <tr className="border-b border-border bg-muted/50">
                {["Tool", "Best for", "Channels", "Pricing model", "Honest fit"].map((heading) => (
                  <th
                    key={heading}
                    scope="col"
                    className="px-4 py-3 text-[13px] font-semibold uppercase leading-snug tracking-[0.06em] text-muted-foreground"
                  >
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {COMPARE_ROWS.map((row, index) => (
                <tr
                  key={row.group}
                  className={`border-b border-border last:border-0 ${index === 0 ? "bg-primary/[0.04]" : ""}`}
                >
                  <th
                    scope="row"
                    className="min-w-[11rem] px-4 py-3.5 align-top text-[15px] font-semibold leading-relaxed text-foreground"
                  >
                    {row.group}
                  </th>
                  <td className="px-4 py-3.5 align-top text-[15px] leading-relaxed text-foreground/80">
                    {row.bestFor}
                  </td>
                  <td className="px-4 py-3.5 align-top text-[15px] leading-relaxed text-foreground/80">
                    {row.channels}
                  </td>
                  <td className="px-4 py-3.5 align-top text-[15px] leading-relaxed text-foreground/80">
                    {row.pricing}
                  </td>
                  <td className="px-4 py-3.5 align-top text-[15px] leading-relaxed text-foreground/80">
                    {row.choose}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <Section
        eyebrow="Switching"
        title="Move your knowledge without starting again"
        lead="Bring your FAQs and documents, and test OraOne on real questions before replacing your widget."
      >
        <ol className="grid gap-3.5 sm:gap-4 md:grid-cols-2 lg:grid-cols-3">
          {SWITCHING_CHECKLIST.map((item, index) => (
            <li key={item} className="h-full rounded-2xl border border-border bg-card p-5">
              <CheckCircle2 className="size-5 text-primary" aria-hidden="true" />
              <p className="mt-3.5 text-[13px] font-semibold uppercase leading-none tracking-[0.08em] text-muted-foreground">
                Step {index + 1}
              </p>
              <p className="mt-2 text-[15px] leading-relaxed text-foreground/85">{item}</p>
            </li>
          ))}
        </ol>
      </Section>

      <Section eyebrow="FAQ" title="Comparison questions" muted>
        <div className="max-w-3xl">
          <Faqs items={[...COMPARE_FAQS]} />
        </div>
      </Section>

      <CtaBand
        title="Test OraOne with your own documents"
        text="Sign up free, add your FAQs, check the answers, then publish. No payment details in free beta."
        primary={PRIMARY_CTA}
      />
    </SiteLayout>
  );
}
