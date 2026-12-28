import { useState, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { adminErrorMessage, type LoadState } from "./admin-live-helpers";
import { Button } from "@/components/ui/button";
import { EmptyState, FeedbackBanner, LoadingButtonLabel, SkeletonCards } from "./system-states";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";

// Shared building blocks for the live admin panels (see admin-live.tsx):
// endpoint loading, panel/empty/table presentation, and the confirmation
// gate every admin write goes through. Non-component helpers live in
// admin-live-helpers.ts. Split out of admin-live.tsx as a pure refactor;
// behaviour is unchanged.

export function Panel<T>({
  title,
  summary,
  state,
  children,
}: {
  title: string;
  summary: string;
  state: LoadState<T>;
  children: (data: T) => ReactNode;
}) {
  return (
    <section className="admin-section" aria-busy={state.kind === "loading"}>
      <h2>{title}</h2>
      <p className="admin-table-summary">{summary}</p>
      {state.kind === "loading" && <SkeletonCards label={`Loading ${title}`} />}
      {state.kind === "error" && <FeedbackBanner kind="error">{state.message}</FeedbackBanner>}
      {state.kind === "ready" && children(state.data)}
    </section>
  );
}

export function Empty({ title, text }: { title: string; text: string }) {
  return <EmptyState title={title}>{text}</EmptyState>;
}

/** Honest state for admin pages the backend has no endpoint for yet. */
export function AdminNeedsSetup({
  title,
  text,
  linkTo,
  linkLabel,
}: {
  title: string;
  text: string;
  linkTo?: string;
  linkLabel?: string;
}) {
  return (
    <section className="admin-section">
      <h2>{title}</h2>
      <Empty title="Not connected yet" text={text} />
      {linkTo && linkLabel ? (
        <p style={{ marginTop: 18 }}>
          <Link to={linkTo} className="ora-state__btn">
            {linkLabel}
          </Link>
        </p>
      ) : null}
    </section>
  );
}

export type Row = { id: string; cells: ReactNode[] };

export function Table({
  columns,
  rows,
  emptyText,
}: {
  columns: string[];
  rows: Row[];
  emptyText: string;
}) {
  if (rows.length === 0) return <Empty title="No records" text={emptyText} />;
  return (
    <div className="admin-table-scroll" tabIndex={0} aria-label="Records table">
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c} scope="col">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              {r.cells.map((cell, i) => (
                <td key={i} data-label={columns[i]}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Confirmation gate for every admin write. The dialog closes only after
 * `onConfirm` resolves (the server accepted the change); a refusal keeps it
 * open and shows the server's message, so success is never assumed.
 */
export function ConfirmWrite({
  triggerLabel,
  triggerDisabled,
  title,
  description,
  confirmLabel,
  onConfirm,
  children,
}: {
  triggerLabel: string;
  triggerDisabled?: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  onConfirm: () => Promise<void>;
  /** Optional extra fields (for example a note) shown above the actions. */
  children?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (busy) return;
        setOpen(next);
        if (next) setError(null);
      }}
    >
      <AlertDialogTrigger asChild>
        <Button type="button" size="sm" variant="outline" disabled={triggerDisabled}>
          {triggerLabel}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        {children}
        {error && <FeedbackBanner kind="error">{error}</FeedbackBanner>}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={busy}>Cancel</AlertDialogCancel>
          <AlertDialogAction
            disabled={busy}
            onClick={(event) => {
              // Keep the dialog open until the server answers.
              event.preventDefault();
              setBusy(true);
              setError(null);
              onConfirm()
                .then(() => setOpen(false))
                .catch((err: unknown) =>
                  setError(
                    adminErrorMessage(
                      err,
                      "The server did not confirm this change. Nothing was saved.",
                    ),
                  ),
                )
                .finally(() => setBusy(false));
            }}
          >
            {busy ? <LoadingButtonLabel>Saving…</LoadingButtonLabel> : confirmLabel}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
