import { createFileRoute, redirect } from "@tanstack/react-router";

// The demo assistant has no overview of its own; its instructions are the entry point.
export const Route = createFileRoute("/app/products/chat/assistants/demo/")({
  beforeLoad: () => {
    throw redirect({ to: "/app/products/chat/assistants/demo/instructions", replace: true });
  },
});
