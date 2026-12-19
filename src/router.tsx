import { createRouter } from "@tanstack/react-router";
import { routeTree } from "./routeTree.gen";
import { PageSkeleton } from "./components/oraone/loading";

// No React Query provider: nothing in the app uses useQuery/useMutation
// (data loads through the API client in effects/loaders), so shipping
// query-core to every public page was dead weight. Re-add it here and in
// __root.tsx together if a feature actually adopts it.
export const getRouter = () => {
  const router = createRouter({
    routeTree,
    // Preview (oraone.in custom domain) and production both serve at root; BASE_URL is "/".
    basepath: import.meta.env.BASE_URL.replace(/\/$/, ""),
    scrollRestoration: true,
    defaultPreload: "intent",
    defaultPreloadStaleTime: 30_000,
    defaultPendingMs: 180,
    defaultPendingMinMs: 200,
    defaultPendingComponent: PageSkeleton,
  });

  return router;
};
