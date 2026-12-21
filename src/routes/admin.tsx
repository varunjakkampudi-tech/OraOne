import { createFileRoute, Link, Outlet } from "@tanstack/react-router";
import { useEffect, useState, useSyncExternalStore } from "react";
import { getMe } from "@/lib/api/auth";
import { isPlatformAdminRole } from "@/lib/api/admin";
import { ApiError, messageOf } from "@/lib/api/client";
import { AdminAccessProvider } from "@/components/oraone/admin-access";
import type { AdminAccess } from "@/lib/admin-access";

const KEY = "oraone-admin-design-preview";

export const Route = createFileRoute("/admin")({
  validateSearch: (s: Record<string, unknown>): { preview?: "design" } =>
    s["preview"] === "design" ? { preview: "design" } : {},
  head: () => ({
    meta: [{ title: "Admin Console · OraOne" }, { name: "robots", content: "noindex, nofollow" }],
  }),
  component: AdminGate,
});

// The design preview renders sample screens without any sign-in. It exists only for
// local development; production builds always verify the signed-in account instead.
const PREVIEW_ALLOWED = import.meta.env.DEV;

type GateState =
  | { kind: "checking" }
  | { kind: "verified"; access: Extract<AdminAccess, { mode: "verified" }> }
  | { kind: "sign-in" }
  | { kind: "restricted"; email: string }
  | { kind: "error"; message: string };

// The preview flag lives in sessionStorage (an external store), so it is
// read with useSyncExternalStore instead of copying it into state from
// an effect. Same-tab writes do not fire storage events, so writes go
// through setPreviewStored, which notifies subscribers itself.
const previewListeners = new Set<() => void>();

function subscribePreview(listener: () => void): () => void {
  previewListeners.add(listener);
  return () => {
    previewListeners.delete(listener);
  };
}

function previewSnapshot(): boolean {
  return PREVIEW_ALLOWED && sessionStorage.getItem(KEY) === "1";
}

function previewServerSnapshot(): boolean {
  return false;
}

function setPreviewStored(on: boolean): void {
  if (on) sessionStorage.setItem(KEY, "1");
  else sessionStorage.removeItem(KEY);
  previewListeners.forEach((listener) => listener());
}

/** Verify the signed-in account as a state value; callers apply it. */
async function fetchGateState(): Promise<Exclude<GateState, { kind: "checking" }>> {
  try {
    const me = await getMe();
    if (isPlatformAdminRole(me.platform_role)) {
      return {
        kind: "verified",
        access: { mode: "verified", email: me.email, platformRole: me.platform_role },
      };
    }
    return { kind: "restricted", email: me.email };
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      return { kind: "sign-in" };
    }
    return {
      kind: "error",
      message: messageOf(error, "Your access could not be verified right now. Nothing was opened."),
    };
  }
}

function AdminGate() {
  const { preview } = Route.useSearch();
  const previewActive = useSyncExternalStore(
    subscribePreview,
    previewSnapshot,
    previewServerSnapshot,
  );
  const [state, setState] = useState<GateState>({ kind: "checking" });
  const [verifyKey, setVerifyKey] = useState(0);

  // Persist the preview flag from the URL (dev only); production builds
  // always clear it so a stale flag can never open the preview.
  useEffect(() => {
    if (!PREVIEW_ALLOWED) {
      setPreviewStored(false);
    } else if (preview === "design") {
      setPreviewStored(true);
    }
  }, [preview]);

  useEffect(() => {
    // The storage check also covers the first pass with ?preview=design,
    // where the effect above has written the flag but previewActive has
    // not re-rendered yet.
    if (previewActive || (PREVIEW_ALLOWED && sessionStorage.getItem(KEY) === "1")) return;
    let cancelled = false;
    void fetchGateState().then((next) => {
      if (!cancelled) setState(next);
    });
    return () => {
      cancelled = true;
    };
  }, [previewActive, verifyKey]);

  const reverify = () => {
    setState({ kind: "checking" });
    setVerifyKey((key) => key + 1);
  };

  if (previewActive)
    return (
      <div className="admin-preview-frame">
        <div
          role="status"
          style={{
            background: "var(--brand-soft)",
            color: "var(--foreground)",
            borderBottom: "1px solid var(--border)",
            padding: "8px 16px",
            fontWeight: 600,
            textAlign: "center",
          }}
        >
          Design preview — not signed in, no admin permissions, all data is sample and actions are
          disabled.{" "}
          <button
            type="button"
            style={{
              textDecoration: "underline",
              background: "none",
              border: 0,
              font: "inherit",
              cursor: "pointer",
            }}
            onClick={() => {
              setPreviewStored(false);
              reverify();
            }}
          >
            Exit preview
          </button>
        </div>
        <AdminAccessProvider access={{ mode: "preview" }}>
          <Outlet />
        </AdminAccessProvider>
      </div>
    );

  if (state.kind === "checking")
    return (
      <main className="container" style={{ padding: "4rem 1rem" }} aria-busy="true">
        <h1>Platform administration</h1>
        <p role="status">Verifying your platform access…</p>
      </main>
    );

  if (state.kind === "verified")
    return (
      <AdminAccessProvider access={state.access}>
        <Outlet />
      </AdminAccessProvider>
    );

  const signInHref = `/auth/sign-in?redirect=${encodeURIComponent(window.location.pathname)}`;
  return (
    <main className="container" style={{ maxWidth: 560, padding: "5rem 1rem" }}>
      {state.kind === "sign-in" && (
        <>
          <h1>Sign in to open the Admin Console</h1>
          <p>
            The Admin Console is limited to platform administrator accounts. Sign in first, then
            your platform role is verified before anything opens.
          </p>
          <p style={{ display: "flex", gap: 12, flexWrap: "wrap", marginTop: 24 }}>
            <a href={signInHref} className="btn btn-primary">
              Sign in
            </a>
            <Link to="/" className="btn">
              Back to home
            </Link>
            {PREVIEW_ALLOWED ? (
              <Link to="/admin" search={{ preview: "design" }} className="btn">
                Open design preview
              </Link>
            ) : null}
          </p>
        </>
      )}
      {state.kind === "restricted" && (
        <>
          <h1>Admin Console is restricted</h1>
          <p>
            You are signed in as {state.email}, but this account does not have a platform
            administrator role, so the Admin Console stays closed. Organization roles do not grant
            platform access.
          </p>
          <p style={{ display: "flex", gap: 12, flexWrap: "wrap", marginTop: 24 }}>
            <Link to="/studio" className="btn btn-primary">
              Open your workspace
            </Link>
            <Link to="/" className="btn">
              Back to home
            </Link>
          </p>
        </>
      )}
      {state.kind === "error" && (
        <>
          <h1>Access could not be verified</h1>
          <p role="alert">{state.message}</p>
          <p style={{ display: "flex", gap: 12, flexWrap: "wrap", marginTop: 24 }}>
            <button type="button" className="btn btn-primary" onClick={reverify}>
              Try again
            </button>
            <Link to="/" className="btn">
              Back to home
            </Link>
          </p>
        </>
      )}
    </main>
  );
}
