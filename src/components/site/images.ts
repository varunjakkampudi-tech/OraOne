// Business photography for the public site (Pexels License; credits in
// docs/IMAGE-CREDITS.md). Optimized WebP, lazy-loaded at render sites.
const PHOTOS = "/media/photos";

/**
 * Responsive variants: every photo ships a 480w sibling
 * (`<name>-480.webp`, ~70% smaller) next to the full-size file, so phones
 * do not download the desktop image. images.test.ts verifies each variant
 * exists, is really 480px wide and is smaller than its source.
 */
export function photoSrcSet(photo: { src: string; width: number }): string | undefined {
  if (photo.width <= 480 || !photo.src.endsWith(".webp")) return undefined;
  const small = photo.src.replace(/\.webp$/, "-480.webp");
  return `${small} 480w, ${photo.src} ${photo.width}w`;
}

/** `sizes` for a half-width hero/feature image. */
export const PHOTO_SIZES_HALF = "(max-width: 768px) 100vw, 50vw";
/** `sizes` for a card in a 1/2/3-column grid. */
export const PHOTO_SIZES_CARD = "(max-width: 640px) 100vw, (max-width: 1024px) 50vw, 33vw";
/** `sizes` for a full-width content image. */
export const PHOTO_SIZES_WIDE = "(max-width: 1024px) 100vw, 960px";

export interface SolutionPhoto {
  src: string;
  alt: string;
  /** Intrinsic file dimensions, so width/height attributes never distort the ratio. */
  width: number;
  height: number;
}

const SOLUTION_PHOTOS: Record<string, SolutionPhoto> = {
  "/solutions/customer-support": {
    src: `${PHOTOS}/india-market-merchant.webp`,
    alt: "Indian market merchant talking with a customer",
    width: 880,
    height: 680,
  },
  "/solutions/lead-generation": {
    src: `${PHOTOS}/boutique-customers.webp`,
    alt: "Boutique customers browsing clothes with help from the shop team",
    width: 960,
    height: 640,
  },
  "/solutions/sales": {
    src: `${PHOTOS}/india-electronics-shop.webp`,
    alt: "Indian electronics shop owner helping a customer",
    width: 960,
    height: 640,
  },
  "/solutions/small-business": {
    src: `${PHOTOS}/india-premium-store.webp`,
    alt: "Indian store owner in a green sari smiling beside shelves in her premium shop",
    width: 1200,
    height: 800,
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
  width: number;
  height: number;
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
    width: 960,
    height: 640,
  },
  "Plumbing services": {
    src: `${PHOTOS}/plumbing-repair.webp`,
    alt: "Plumber's hands fitting steel pipework under a sink",
    width: 960,
    height: 640,
  },
  "Fitness studio": {
    src: `${PHOTOS}/fitness-studio.webp`,
    alt: "Group fitness class exercising together in a bright studio",
    width: 960,
    height: 640,
  },
  "Online shop": {
    src: `${PHOTOS}/online-shop-packing.webp`,
    alt: "Online shop owner packing orders into boxes beside a laptop",
    width: 960,
    height: 640,
  },
  "CA or law practice": {
    src: `${PHOTOS}/professional-practice.webp`,
    alt: "Professional adviser reviewing documents with clients at an office table",
    width: 960,
    height: 640,
  },
  "Real estate agency": {
    src: `${PHOTOS}/letting-agency.webp`,
    alt: "Real estate agent holding up house keys at the front door of a home",
    width: 960,
    height: 640,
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
    width: 1200,
    height: 800,
  },
  inbox: {
    src: `${PHOTOS}/retail-counter.webp`,
    alt: "Shop owner checking new enquiries at the counter",
    width: 960,
    height: 640,
  },
  salons: {
    src: `${PHOTOS}/shop-owner-customer.webp`,
    alt: "Studio owner welcoming a customer at the front desk",
    width: 960,
    height: 640,
  },
  clinics: {
    src: `${PHOTOS}/dental-clinic.webp`,
    alt: "Patient speaking with the receptionist at a clinic front desk",
    width: 960,
    height: 640,
  },
  retail: {
    src: `${PHOTOS}/india-textile-shop.webp`,
    alt: "Textile shop owner helping a customer choose fabric",
    width: 960,
    height: 696,
  },
  cafe: {
    src: `${PHOTOS}/cafe-counter.webp`,
    alt: "Cafe team member serving a customer across the counter",
    width: 960,
    height: 641,
  },
  homeServices: {
    src: `${PHOTOS}/plumbing-repair.webp`,
    alt: "Home services professional repairing pipework",
    width: 960,
    height: 640,
  },
} as const;
