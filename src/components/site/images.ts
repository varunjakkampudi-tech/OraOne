// Business photography for the public site (Pexels License; credits in
// docs/IMAGE-CREDITS.md). Optimized WebP, lazy-loaded at render sites.
const PHOTOS = "/media/photos";

const SOLUTION_IMAGE: Record<string, string> = {
  "/solutions/customer-support": `${PHOTOS}/cafe-counter.webp`,
  "/solutions/lead-generation": `${PHOTOS}/boutique-customers.webp`,
  "/solutions/sales": `${PHOTOS}/retail-counter.webp`,
  "/solutions/small-business": `${PHOTOS}/shop-owner-customer.webp`,
};

export const BUSINESS_PHOTOS = [
  {
    src: `${PHOTOS}/shop-owner-customer.webp`,
    alt: "Shop owner smiling while helping a customer at the counter",
  },
  {
    src: `${PHOTOS}/retail-counter.webp`,
    alt: "Customer talking with staff at a bright retail counter",
  },
  {
    src: `${PHOTOS}/boutique-customers.webp`,
    alt: "Customers receiving their purchases at a boutique counter",
  },
  { src: `${PHOTOS}/cafe-counter.webp`, alt: "Customers placing an order at a cafe counter" },
] as const;

export function solutionImage(path: string): string | undefined {
  return SOLUTION_IMAGE[path];
}
