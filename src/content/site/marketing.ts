import { homePage } from "./home";
import { marketingCompanyPages } from "./marketing-company";
import { marketingProductPages } from "./marketing-products";
import { marketingSolutionPages } from "./marketing-solutions";
import type { SitePage } from "./types";

// Marketing pages. Plain language, short copy, and an honest status on every capability.
// Use cases are illustrative examples of the intended workflow, not customers or results.
// Page data lives in the marketing-* sibling files, grouped by section; the order below
// is the site order.

export const marketingPages: SitePage[] = [
  homePage,
  ...marketingProductPages,
  ...marketingSolutionPages,
  ...marketingCompanyPages,
];
