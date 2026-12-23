import { Link } from "@tanstack/react-router";
import {
  ArrowLeft,
  CheckCircle2,
  CircleAlert,
  Compass,
  Inbox,
  Info,
  Loader2,
  LockKeyhole,
  ServerCrash,
  WifiOff,
  Wrench,
  X,
} from "lucide-react";
import { useState, useSyncExternalStore, type ReactNode } from "react";
import "./system-states.css";

/**
 * Shared system-state surfaces: loading, error, access, empty and feedback.
 * Wording is honest by construction — the only contact shown is the
 * confirmed, monitored mailbox (founder@oraone.in, see SUPPORT.md), and no
 * return time, phone number or price is ever invented here.
 */
export const SUPPORT_EMAIL = "founder@oraone.in";

export function OraMark({ className = "ora-state__mark" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 40 40" role="img" aria-label="OraOne">
      <circle cx="20" cy="20" r="14" fill="none" stroke="#0F5C54" strokeWidth="5" />
      <circle cx="20" cy="20" r="4.5" fill="#E8A33D" />
    </svg>
  );
}

function StateShell({ children }: { children: ReactNode }) {
  return (
    <div className="ora-state">
      <header className="ora-state__bar">
        <Link to="/" className="ora-state__brand">
          <OraMark />
          OraOne
        </Link>
        <Link to="/" className="ora-state__home">
          <ArrowLeft size={16} aria-hidden="true" /> Back to Home
        </Link>
      </header>
      <main className="ora-state__main">{children}</main>
      <footer className="ora-state__foot">
        Need help? Email <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a>
      </footer>
    </div>
  );
}

function StateCard({
  icon,
  tone,
  title,
  children,
  actions,
  note,
  role,
}: {
  icon: ReactNode;
  tone?: "warn" | "error";
  title: string;
  children: ReactNode;
  actions?: ReactNode;
  note?: ReactNode;
  role?: "alert" | "status";
}) {
  return (
    <section className="ora-state__card" role={role}>
      <div className={`ora-state__icon${tone ? ` ora-state__icon--${tone}` : ""}`}>{icon}</div>
      <h1>{title}</h1>
      <p>{children}</p>
      {actions ? <div className="ora-state__actions">{actions}</div> : null}
      {note ? <p className="ora-state__note">{note}</p> : null}
    </section>
  );
}

export function NotFoundState() {
  return (
    <StateShell>
      <StateCard
        icon={<Compass aria-hidden="true" />}
        title="Page not found"
        actions={
          <Link to="/" className="ora-state__btn">
            Back to Home
          </Link>
        }
      >
        We couldn&rsquo;t find the page you&rsquo;re looking for. It may have been moved, or the
        link might be old.
      </StateCard>
    </StateShell>
  );
}

export function ServerErrorState({ onRetry }: { onRetry?: () => void }) {
  return (
    <StateShell>
      <StateCard
        icon={<ServerCrash aria-hidden="true" />}
        tone="warn"
        title="Something went wrong"
        role="alert"
        actions={
          <>
            <button
              type="button"
              className="ora-state__btn"
              onClick={() => (onRetry ? onRetry() : window.location.reload())}
            >
              Try again
            </button>
            <Link to="/" className="ora-state__btn ora-state__btn--ghost">
              Back to Home
            </Link>
          </>
        }
        note="Your data is safe. If this keeps happening, email us and tell us what you were doing."
      >
        This page could not load. Check your connection and try again in a moment.
      </StateCard>
    </StateShell>
  );
}

export function OfflineState() {
  const [stillOffline, setStillOffline] = useState(false);
  return (
    <StateShell>
      <StateCard
        icon={<WifiOff aria-hidden="true" />}
        tone="warn"
        title="You&rsquo;re offline"
        role="alert"
        actions={
          <button
            type="button"
            className="ora-state__btn"
            onClick={() => {
              if (navigator.onLine) window.location.reload();
              else setStillOffline(true);
            }}
          >
            Retry connection
          </button>
        }
        note={
          stillOffline ? "Still no connection. Check Wi-Fi or mobile data, then retry." : undefined
        }
      >
        Check your internet connection and try again to open OraOne.
      </StateCard>
    </StateShell>
  );
}

/**
 * Maintenance surface. No return time is shown: a time is only ever added
 * when operations has confirmed one, never as a placeholder.
 */
export function MaintenanceState() {
  return (
    <StateShell>
      <StateCard
        icon={<Wrench aria-hidden="true" />}
        title="Quick maintenance"
        role="status"
        actions={
          <button type="button" className="ora-state__btn" onClick={() => window.location.reload()}>
            Check status
          </button>
        }
        note="We will be back as soon as the work is done. Please check again in a little while."
      >
        We&rsquo;re making OraOne faster for your front desk.
      </StateCard>
    </StateShell>
  );
}

export function AccessState({
  title,
  children,
  actions,
}: {
  title: string;
  children: ReactNode;
  actions: ReactNode;
}) {
  return (
    <StateShell>
      <StateCard icon={<LockKeyhole aria-hidden="true" />} title={title} actions={actions}>
        {children}
      </StateCard>
    </StateShell>
  );
}

export function EmptyState({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="ora-empty">
      <div className="ora-state__icon">
        <Inbox aria-hidden="true" />
      </div>
      <h2>{title}</h2>
      <p>{children}</p>
      {action ? <div className="ora-state__actions">{action}</div> : null}
    </section>
  );
}

export function SuccessState({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <StateShell>
      <StateCard
        icon={<CheckCircle2 aria-hidden="true" />}
        title={title}
        role="status"
        actions={action}
      >
        {children}
      </StateCard>
    </StateShell>
  );
}

export function FeedbackBanner({
  kind,
  children,
  onDismiss,
}: {
  kind: "success" | "error" | "info";
  children: ReactNode;
  onDismiss?: () => void;
}) {
  const Icon = kind === "success" ? CheckCircle2 : kind === "error" ? CircleAlert : Info;
  return (
    <div
      className={`ora-feedback ora-feedback--${kind}`}
      role={kind === "error" ? "alert" : "status"}
    >
      <Icon aria-hidden="true" />
      <div className="ora-feedback__body">{children}</div>
      {onDismiss ? (
        <button
          type="button"
          className="ora-feedback__close"
          aria-label="Dismiss message"
          onClick={onDismiss}
        >
          <X size={18} aria-hidden="true" />
        </button>
      ) : null}
    </div>
  );
}

export function FieldError({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <p className="ora-field-error" id={id} role="alert">
      <CircleAlert aria-hidden="true" />
      {children}
    </p>
  );
}

export function SplashLoader({ label = "Opening OraOne…" }: { label?: string }) {
  return (
    <div className="ora-splash" role="status" aria-busy="true">
      <OraMark />
      <strong>OraOne</strong>
      <p>{label}</p>
      <div className="ora-splash__track" aria-hidden="true">
        <span />
      </div>
      <span className="sr-only">Loading</span>
    </div>
  );
}

export function SkeletonCards({
  count = 3,
  label = "Loading",
}: {
  count?: number;
  label?: string;
}) {
  return (
    <div className="ora-skeleton-grid" role="status" aria-busy="true" aria-label={label}>
      {Array.from({ length: count }, (_, i) => (
        <div className="ora-skeleton-card" key={i} aria-hidden="true">
          <div className="ora-skeleton-line" style={{ width: "45%" }} />
          <div className="ora-skeleton-line" style={{ width: "80%", height: 22 }} />
          <div className="ora-skeleton-line" style={{ width: "65%" }} />
        </div>
      ))}
      <span className="sr-only">{label}…</span>
    </div>
  );
}

export function LoadingButtonLabel({ children }: { children: ReactNode }) {
  return (
    <>
      <Loader2 size={17} aria-hidden="true" className="animate-spin" />
      {children}
    </>
  );
}

function subscribeOnline(listener: () => void): () => void {
  window.addEventListener("online", listener);
  window.addEventListener("offline", listener);
  return () => {
    window.removeEventListener("online", listener);
    window.removeEventListener("offline", listener);
  };
}

/** Fixed banner shown only while the browser reports no connection. */
export function OfflineBanner() {
  const online = useSyncExternalStore(
    subscribeOnline,
    () => navigator.onLine,
    () => true,
  );
  if (online) return null;
  return (
    <div className="ora-offline-banner" role="alert">
      <WifiOff aria-hidden="true" />
      <span>You&rsquo;re offline. Changes will not save until your connection returns.</span>
      <button type="button" onClick={() => window.location.reload()}>
        Retry
      </button>
    </div>
  );
}
