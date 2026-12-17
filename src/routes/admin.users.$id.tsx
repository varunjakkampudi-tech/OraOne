import { createFileRoute } from "@tanstack/react-router";
import { pageHead } from "@/lib/oraone";
import { lazy, Suspense } from "react";
import { RouteLoader } from "@/components/oraone/route-loader";
const AdminPage = lazy(() =>
  import("@/components/oraone/admin").then((m) => ({ default: m.AdminPage })),
);

export const Route = createFileRoute("/admin/users/$id")({
  head: () => pageHead("User Details \u00b7 Admin / Users", "/admin/users/$id"),
  component: Page,
});
function Page() {
  const { id } = Route.useParams();
  return (
    <Suspense fallback={<RouteLoader />}>
      <AdminPage title="User Details" pagePath="/admin/users/$id" recordId={id} />
    </Suspense>
  );
}
