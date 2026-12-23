import { useSyncExternalStore } from "react";
import { useRouterState } from "@tanstack/react-router";
import "./system-states.css";

// Hydration gate without a set-state-in-effect: the server snapshot is
// false and the client snapshot is true, so the first client pass matches
// the SSR markup and React re-renders once mounted. Nothing ever changes
// after that, so the subscription is a no-op.
const subscribeNever = () => () => {};
const clientMounted = () => true;
const serverMounted = () => false;

export function NavigationProgress() {
  const mounted = useSyncExternalStore(subscribeNever, clientMounted, serverMounted);
  const pending = useRouterState({ select: (s) => s.status === "pending" });
  return mounted && pending ? (
    <div className="navigation-progress" role="status" aria-label="Loading page">
      <span />
      <span className="sr-only">Loading page</span>
    </div>
  ) : null;
}

export function ChartSkeleton() {
  return (
    <div className="chart-skeleton" role="status" aria-label="Loading chart">
      <div className="skeleton-line" />
      <div className="skeleton-chart" />
      <span className="sr-only">Loading chart</span>
    </div>
  );
}

export function PageSkeleton() {
  const path = useRouterState({ select: (s) => s.location.pathname });
  const form = path.startsWith("/auth") || path.startsWith("/onboarding");
  return (
    <div
      className={`page-skeleton ${form ? "form-skeleton" : ""}`}
      role="status"
      aria-label="Loading page"
      aria-busy="true"
    >
      <div className="skeleton-line skeleton-short" />
      <div className="skeleton-line skeleton-title" />
      <div className="skeleton-line" />
      {form ? (
        <div className="skeleton-fields">
          {[0, 1, 2].map((i) => (
            <div className="skeleton-field" key={i} />
          ))}
        </div>
      ) : (
        <>
          <div className="skeleton-metrics">
            {[0, 1, 2].map((i) => (
              <div className="skeleton-field" key={i} />
            ))}
          </div>
          <div className="skeleton-chart" />
        </>
      )}
      <span className="sr-only">Loading page</span>
    </div>
  );
}
