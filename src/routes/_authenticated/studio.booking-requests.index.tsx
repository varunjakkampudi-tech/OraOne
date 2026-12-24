import { createFileRoute, lazyRouteComponent } from "@tanstack/react-router";

export const Route = createFileRoute("/_authenticated/studio/booking-requests/")({
  head: () => ({
    meta: [
      { title: "Booking requests · OraOne" },
      {
        name: "description",
        content: "Booking requests from your website chat, ready to confirm or decline.",
      },
      { property: "og:title", content: "Booking requests · OraOne" },
      { property: "og:type", content: "website" },
      { name: "robots", content: "noindex" },
    ],
  }),
  component: lazyRouteComponent(
    () => import("@/components/oraone/studio-booking-requests"),
    "BookingRequestsPage",
  ),
});
