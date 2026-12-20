// Business photography for the public site (Pexels License; credits in
// docs/IMAGE-CREDITS.md). Optimized WebP, lazy-loaded at render sites.
const PHOTOS = "/media/photos";

export interface SolutionPhoto {
  src: string;
  alt: string;
}

const SOLUTION_PHOTOS: Record<string, SolutionPhoto> = {
  "/solutions/customer-support": {
    src: `${PHOTOS}/cafe-counter.webp`,
    alt: "Cafe team member serving a customer across the counter",
  },
  "/solutions/lead-generation": {
    src: `${PHOTOS}/boutique-customers.webp`,
    alt: "Boutique customers browsing clothes with help from the shop team",
  },
  "/solutions/sales": {
    src: `${PHOTOS}/retail-counter.webp`,
    alt: "Retail assistant helping a customer at the shop counter",
  },
  "/solutions/small-business": {
    src: `${PHOTOS}/shop-owner-customer.webp`,
    alt: "Small shop owner talking with a customer in the shop",
  },
};

export function solutionPhoto(path: string): SolutionPhoto | undefined {
  return SOLUTION_PHOTOS[path];
}

export function solutionImage(path: string): string | undefined {
  return SOLUTION_PHOTOS[path]?.src;
}

export interface UseCasePhoto {
  src: string;
  alt: string;
}

/**
 * One industry-matched photo per home use-case card, keyed by the exact
 * industry label in src/content/site/home.ts. No card repeats another
 * card's photo; images.test.ts pins the keys to the use-case list so a new
 * industry cannot silently fall back to a mismatched picture.
 */
export const USE_CASE_PHOTOS: Record<string, UseCasePhoto> = {
  "Dental clinic": {
    src: `${PHOTOS}/dental-clinic.webp`,
    alt: "Patient with toothache speaking to the receptionist at a dental clinic front desk",
  },
  "Plumbing and heating": {
    src: `${PHOTOS}/plumbing-repair.webp`,
    alt: "Plumber's hands fitting steel pipework under a sink",
  },
  "Fitness studio": {
    src: `${PHOTOS}/fitness-studio.webp`,
    alt: "Group fitness class exercising together in a bright studio",
  },
  "Online shop": {
    src: `${PHOTOS}/online-shop-packing.webp`,
    alt: "Online shop owner packing orders into boxes beside a laptop",
  },
  "Accountancy or law practice": {
    src: `${PHOTOS}/professional-practice.webp`,
    alt: "Professional adviser reviewing documents with clients at an office table",
  },
  "Letting agency": {
    src: `${PHOTOS}/letting-agency.webp`,
    alt: "Letting agent holding up house keys at the front door of a home",
  },
};

export function photoForUseCase(industry: string): UseCasePhoto | undefined {
  return USE_CASE_PHOTOS[industry];
}
