// Image paths for the public site. Only illustrative generated art is used here.
// Real studio screenshots are intentionally not published: the captures show a personal
// account email in the header. Product framing uses labelled sample-data mockups instead.

const GEN = "/media/generated";

const SOLUTION_IMAGE: Record<string, string> = {
  "/solutions/customer-support": `${GEN}/solution-support.webp`,
  "/solutions/lead-generation": `${GEN}/solution-leads.webp`,
  "/solutions/sales": `${GEN}/solution-sales.webp`,
  "/solutions/small-business": `${GEN}/solution-small.webp`,
};

export function solutionImage(path: string): string | undefined {
  return SOLUTION_IMAGE[path];
}
