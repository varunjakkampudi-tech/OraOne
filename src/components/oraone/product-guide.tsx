// Plain-language guide shown on a /studio screen. Copy describes what the code does today.
// Use it directly under the screen's PageHeader (or its h1). It stays collapsed
// by default so the screen's own content comes first, like the approved design;
// one tap opens the full explanation.

import { ChevronDown, Info } from "lucide-react";

export type ProductGuideTerm = {
  /** The label as the screen shows it, for example "Connected" or "Already a lead". */
  term: string;
  /** One short sentence in plain language. */
  meaning: string;
};

export type ProductGuideProps = {
  /** One or two short sentences describing what the screen is for. */
  whatItDoes: string;
  /** Things the business needs before this screen works. Each item is one short sentence. */
  needs: readonly [string, ...string[]];
  /** Optional labelled meanings for statuses, channels, or outcomes shown on the screen. */
  terms?: readonly ProductGuideTerm[];
  /** Heading above the terms. Defaults to "Key terms". */
  termsHeading?: string;
};

export function ProductGuide({
  whatItDoes,
  needs,
  terms = [],
  termsHeading = "Key terms",
}: ProductGuideProps) {
  return (
    <section aria-label="About this screen" className="mt-4">
      <details className="group rounded-xl border border-border bg-card shadow-sm">
        <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
          <Info className="size-4 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0 flex-1">About this screen</span>
          <ChevronDown
            className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180"
            aria-hidden="true"
          />
        </summary>
        <div className="grid gap-5 border-t border-border p-5 text-sm sm:p-6">
          <div className="grid gap-1">
            <h2 className="text-[15px] font-semibold tracking-tight">What this does</h2>
            <p className="leading-relaxed text-muted-foreground">{whatItDoes}</p>
          </div>

          <div className="grid gap-1">
            <h2 className="text-[15px] font-semibold tracking-tight">
              What you need before it works
            </h2>
            <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
              {needs.map((need) => (
                <li key={need}>{need}</li>
              ))}
            </ul>
          </div>

          {terms.length > 0 && (
            <div className="grid gap-2">
              <h2 className="text-[15px] font-semibold tracking-tight">{termsHeading}</h2>
              <dl className="grid gap-3 sm:grid-cols-2">
                {terms.map((item) => (
                  <div key={item.term} className="grid gap-0.5">
                    <dt className="font-medium">{item.term}</dt>
                    <dd className="text-muted-foreground">{item.meaning}</dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </div>
      </details>
    </section>
  );
}
