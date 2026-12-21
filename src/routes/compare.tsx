import { createFileRoute } from "@tanstack/react-router";
import { ComparePage } from "@/components/site/compare-page";
import { COMPARE_FAQS } from "@/content/site/compare";
import { pageHead } from "@/lib/oraone";

export const Route = createFileRoute("/compare")({
  head: () => {
    const head = pageHead("Compare", "/compare");
    return {
      ...head,
      scripts: [
        ...head.scripts,
        {
          type: "application/ld+json",
          children: JSON.stringify({
            "@context": "https://schema.org",
            "@type": "FAQPage",
            mainEntity: COMPARE_FAQS.map((faq) => ({
              "@type": "Question",
              name: faq.q,
              acceptedAnswer: { "@type": "Answer", text: faq.a },
            })),
          }),
        },
      ],
    };
  },
  component: ComparePage,
});
