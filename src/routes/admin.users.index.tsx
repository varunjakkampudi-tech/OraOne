import { createFileRoute } from "@tanstack/react-router";
import { pageHead } from "@/lib/oraone";
import { lazy, Suspense } from "react";
import { RouteLoader } from "@/components/oraone/route-loader";
const AdminPage = lazy(() =>
  import("@/components/oraone/admin").then((m) => ({ default: m.AdminPage })),
);
const AdminLiveUsers = lazy(() =>
  import("@/components/oraone/admin-live").then((m) => ({ default: m.AdminLiveUsers })),
);

export const Route = createFileRoute("/admin/users/")({
  head: () => pageHead("Users · Admin", "/admin/users"),
  component: Page,
});
function Page() {
  return (
    <Suspense fallback={<RouteLoader />}>
      <AdminPage title="Users" pagePath="/admin/users">
        <Suspense fallback={<RouteLoader />}>
          <AdminLiveUsers />
        </Suspense>
      </AdminPage>
    </Suspense>
  );
}
