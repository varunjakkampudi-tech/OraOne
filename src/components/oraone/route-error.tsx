import { useRouter } from "@tanstack/react-router";
import { FeedbackBanner, ServerErrorState } from "./system-states";

// Shown when a route fails to load (for example a rate limit or a dropped
// connection). It explains the problem in plain words and offers a retry, so
// the visitor is never stuck.
export function RouteError({ error, reset }: { error: unknown; reset: () => void }) {
  const router = useRouter();
  const detail = error instanceof Error ? error.message : "";
  const rateLimited = /too many requests/i.test(detail);
  if (rateLimited) {
    return (
      <div style={{ maxWidth: 640, margin: "0 auto", padding: "48px 20px" }}>
        <FeedbackBanner kind="info">
          <strong>Please wait a moment.</strong> There have been a lot of requests in the last
          minute. Try again shortly — your data is safe.
        </FeedbackBanner>
        <p style={{ textAlign: "center", marginTop: 20 }}>
          <button
            type="button"
            className="ora-state__btn"
            onClick={async () => {
              await router.invalidate();
              reset();
            }}
          >
            Try again
          </button>
        </p>
      </div>
    );
  }
  return (
    <ServerErrorState
      onRetry={async () => {
        // Re-run the route loaders, then clear the error boundary.
        await router.invalidate();
        reset();
      }}
    />
  );
}
