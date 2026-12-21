import { createFileRoute, redirect } from "@tanstack/react-router";

// A workspace opens on its settings; there is no separate overview screen.
export const Route = createFileRoute("/app/workspaces/$id/")({
  beforeLoad: ({ params }) => {
    throw redirect({
      to: "/app/workspaces/$id/settings",
      params: { id: params.id },
      replace: true,
    });
  },
});
