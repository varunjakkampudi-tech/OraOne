import { createFileRoute } from "@tanstack/react-router";
import { pageHead } from "@/lib/oraone";
import { lazy, Suspense } from "react";
import { RouteLoader } from "@/components/oraone/route-loader";
const AdminPage = lazy(() =>
  import("@/components/oraone/admin").then((m) => ({ default: m.AdminPage })),
);
const AdminNeedsSetup = lazy(() =>
  import("@/components/oraone/admin-live").then((m) => ({ default: m.AdminNeedsSetup })),
);

export const Route = createFileRoute("/admin/users/$id")({
  head: () => pageHead("User Details · Admin / Users", "/admin/users/$id"),
  component: Page,
});
function Page() {
  const { id } = Route.useParams();
  return (
    <Suspense fallback={<RouteLoader />}>
      <AdminPage title="User Details" pagePath="/admin/users/$id" recordId={id}>
        <Suspense fallback={<RouteLoader />}>
          <AdminNeedsSetup
            title="User details"
            text="The platform user directory is available on the Users page, but there is no per-user detail endpoint yet, so individual account details, role changes, suspension and sign-out controls are not available here. Nothing is simulated."
            linkTo="/admin/users"
            linkLabel="Open users"
          />
        </Suspense>
      </AdminPage>
    </Suspense>
  );
}
