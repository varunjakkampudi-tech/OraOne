import { CheckCircle2 } from "lucide-react";
import { COMPARE_FAQS, COMPARE_ROWS, SWITCHING_CHECKLIST } from "@/content/site/compare";
import { CONTAINER, PRIMARY_CTA, TYPE } from "./layout";
import { SiteLayout } from "./SiteLayout";
import { CtaBand, Eyebrow, PrimaryLink, Section, SecondaryLink } from "./templates-primitives";
import { Faqs } from "./templates-sections";

export function ComparePage() {
  return (
    <SiteLayout>
      <section className="py-12 md:py-16">
        <div className={CONTAINER}>
          <div className="max-w-3xl">
            <Eyebrow>Compare AI chat tools</Eyebrow>
            <h1 className={`mt-3 ${TYPE.pageTitle}`}>OraOne vs other AI chat and WhatsApp tools</h1>
            <p className={`mt-5 ${TYPE.lead} text-muted-foreground`}>
              A plain comparison for Indian small businesses and startups. OraOne is a focused AI
              front desk for website enquiries today — not a full helpdesk, agent builder or
              WhatsApp platform yet.
            </p>
            <div className="mt-7 flex flex-wrap gap-3">
              <PrimaryLink link={PRIMARY_CTA} />
              <SecondaryLink link={{ label: "View features", to: "/features" }} />
            </div>
          </div>
        </div>
      </section>

      <Section
        eyebrow="Comparison"
        title="Choose by the job, not by the longest feature list"
        lead="Competitor plans and channels change often, so this table compares fit and pricing model rather than copying prices that may go stale."
        muted
      >
        <div className="overflow-x-auto rounded-xl border border-border bg-background">
          <table className="min-w-[980px] w-full border-collapse text-left">
            <caption className="sr-only">
              Comparison of OraOne with AI helpdesk, live chat, agent builder, WhatsApp and
              enterprise conversational AI tools
            </caption>
            <thead>
              <tr className="border-b border-border bg-muted/50">
                {["Tool", "Best for", "Channels", "Pricing model", "Honest fit"].map((heading) => (
                  <th key={heading} scope="col" className={`px-5 py-4 ${TYPE.small} font-semibold`}>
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
                  <th scope="row" className={`px-5 py-5 align-top ${TYPE.small} font-semibold`}>
                    {row.group}
                  </th>
                  <td className={`px-5 py-5 align-top ${TYPE.small} text-foreground/80`}>
                    {row.bestFor}
                  </td>
                  <td className={`px-5 py-5 align-top ${TYPE.small} text-foreground/80`}>
                    {row.channels}
                  </td>
                  <td className={`px-5 py-5 align-top ${TYPE.small} text-foreground/80`}>
                    {row.pricing}
                  </td>
                  <td className={`px-5 py-5 align-top ${TYPE.small} text-foreground/80`}>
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
        lead="Your FAQs and documents are the valuable part. Bring them with you and test OraOne against real customer questions before replacing your current widget."
      >
        <ol className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {SWITCHING_CHECKLIST.map((item, index) => (
            <li key={item} className="rounded-xl border border-border bg-background p-5">
              <CheckCircle2 className="size-5 text-primary" aria-hidden="true" />
              <p className={`mt-3 ${TYPE.caption} font-semibold uppercase text-muted-foreground`}>
                Step {index + 1}
              </p>
              <p className={`mt-2 ${TYPE.body} text-foreground/80`}>{item}</p>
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
        text="Sign up free, add your FAQs and price list, and check the answers before you publish. No payment details are collected in free beta."
        primary={PRIMARY_CTA}
      />
    </SiteLayout>
  );
}
