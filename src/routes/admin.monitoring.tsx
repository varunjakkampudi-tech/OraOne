import { createFileRoute } from "@tanstack/react-router";
import { pageHead } from "@/lib/oraone";
import { lazy, Suspense } from "react";
import { RouteLoader } from "@/components/oraone/route-loader";
const AdminPage = lazy(() =>
  import("@/components/oraone/admin").then((m) => ({ default: m.AdminPage })),
);
const AdminVoiceLatencyPanel = lazy(() =>
  import("@/components/oraone/admin-voice-latency").then((m) => ({
    default: m.AdminVoiceLatencyPanel,
  })),
);

export const Route = createFileRoute("/admin/monitoring")({
  head: () => pageHead("Monitoring Health \u00b7 Admin", "/admin/monitoring"),
  component: Page,
});
function Page() {
  return (
    <Suspense fallback={<RouteLoader />}>
      <AdminPage title="Monitoring Health" pagePath="/admin/monitoring">
        <Suspense fallback={<RouteLoader />}>
          <AdminVoiceLatencyPanel />
        </Suspense>
      </AdminPage>
    </Suspense>
  );
}
