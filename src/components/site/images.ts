// Business photography for the public site (Pexels License; credits in
// docs/IMAGE-CREDITS.md). Optimized WebP, lazy-loaded at render sites.
const PHOTOS = "/media/photos";

export interface SolutionPhoto {
  src: string;
  alt: string;
}

const SOLUTION_PHOTOS: Record<string, SolutionPhoto> = {
  "/solutions/customer-support": {
    src: `${PHOTOS}/india-market-merchant.webp`,
    alt: "Indian market merchant talking with a customer",
  },
  "/solutions/lead-generation": {
    src: `${PHOTOS}/boutique-customers.webp`,
    alt: "Boutique customers browsing clothes with help from the shop team",
  },
  "/solutions/sales": {
    src: `${PHOTOS}/india-electronics-shop.webp`,
    alt: "Indian electronics shop owner helping a customer",
  },
  "/solutions/small-business": {
    src: `${PHOTOS}/india-premium-store.webp`,
    alt: "Indian store owner in a green sari smiling beside shelves in her premium shop",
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
  "Plumbing services": {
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
  "CA or law practice": {
    src: `${PHOTOS}/professional-practice.webp`,
    alt: "Professional adviser reviewing documents with clients at an office table",
  },
  "Real estate agency": {
    src: `${PHOTOS}/letting-agency.webp`,
    alt: "Real estate agent holding up house keys at the front door of a home",
  },
};

export function photoForUseCase(industry: string): UseCasePhoto | undefined {
  return USE_CASE_PHOTOS[industry];
}

/** Landing hero + local-business cards (Stitch landing, 2026-12-23). */
export const LANDING_PHOTOS = {
  hero: {
    src: `${PHOTOS}/india-premium-store.webp`,
    alt: "Indian local business owner welcoming customers in her store",
  },
  inbox: {
    src: `${PHOTOS}/retail-counter.webp`,
    alt: "Shop owner checking new enquiries at the counter",
  },
  salons: {
    src: `${PHOTOS}/shop-owner-customer.webp`,
    alt: "Studio owner welcoming a customer at the front desk",
  },
  clinics: {
    src: `${PHOTOS}/dental-clinic.webp`,
    alt: "Patient speaking with the receptionist at a clinic front desk",
  },
  retail: {
    src: `${PHOTOS}/india-textile-shop.webp`,
    alt: "Textile shop owner helping a customer choose fabric",
  },
  cafe: {
    src: `${PHOTOS}/cafe-counter.webp`,
    alt: "Cafe team member serving a customer across the counter",
  },
  homeServices: {
    src: `${PHOTOS}/plumbing-repair.webp`,
    alt: "Home services professional repairing pipework",
  },
} as const;
