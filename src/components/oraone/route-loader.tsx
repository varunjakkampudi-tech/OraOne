import { Loader2 } from "lucide-react";
import "./system-states.css";

// Shown while a route's code or data is loading. Announced to assistive tech
// once, so screen readers hear "Loading" without repeated noise.
export function RouteLoader({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" aria-busy="true" className="ora-route-loader">
      <Loader2 aria-hidden="true" />
      <span>{label}…</span>
    </div>
  );
}
