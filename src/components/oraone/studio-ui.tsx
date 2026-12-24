import type { ReactNode } from "react";
import { CircleAlert, Info, Loader2, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { citationLabel, type Citation } from "@/lib/citations";

// Shared pieces of the /studio screens. Tailwind utilities and src/components/ui only.

export function Notice({
  kind = "info",
  children,
}: {
  kind?: "info" | "error";
  children: ReactNode;
}) {
  return (
    <p
      role={kind === "error" ? "alert" : "status"}
      className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-[13px] leading-snug ${kind === "error" ? "border-destructive/40 bg-destructive/5 text-destructive" : "border-border bg-accent text-foreground"}`}
    >
      {kind === "error" ? (
        <CircleAlert className="mt-px size-4 shrink-0" aria-hidden="true" />
      ) : (
        <Info className="mt-px size-4 shrink-0 text-primary" aria-hidden="true" />
      )}
      <span className="min-w-0">{children}</span>
    </p>
  );
}

/** Error with a plain-language retry. Used when a live query fails. */
export function ErrorNotice({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: (() => void) | undefined;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-destructive/40 bg-destructive/5 px-3 py-2 text-[13px] text-destructive">
      <span role="alert" className="flex min-w-0 items-start gap-2">
        <CircleAlert className="mt-px size-4 shrink-0" aria-hidden="true" />
        {message}
      </span>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Loading({ label }: { label: string }) {
  return (
    <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
      <Loader2
        className="size-4 animate-spin text-primary motion-reduce:animate-none"
        aria-hidden="true"
      />
      {label}
    </p>
  );
}

/** Rows shaped like the list they stand in for, so the layout does not jump when data arrives. */
export function ListSkeleton({ rows = 3, label }: { rows?: number; label: string }) {
  return (
    <div role="status" aria-label={label} className="grid gap-2">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-12 w-full rounded-lg border border-border" />
      ))}
    </div>
  );
}

/** "Live" appears only when a real query returned data. Callers pass `live` from that result. */
export function LiveBadge({ live }: { live: boolean }) {
  if (!live) return null;
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-(--success-soft) px-2.5 py-0.5 text-xs font-medium text-(--success)">
      <span className="size-1.5 rounded-full bg-(--success)" aria-hidden="true" />
      Live
    </span>
  );
}

export function PageHeader({
  title,
  description,
  live = false,
  action,
}: {
  title: string;
  description: string;
  live?: boolean;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-2.5">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-[21px] leading-tight font-semibold tracking-[-0.03em] sm:text-[23px]">
            {title}
          </h1>
          <LiveBadge live={live} />
        </div>
        <p className="mt-0.5 max-w-xl text-[13px] leading-snug text-muted-foreground">
          {description}
        </p>
      </div>
      {action && <div className="w-full sm:w-auto">{action}</div>}
    </div>
  );
}

/** Empty state: what is missing, why, and one next action. */
export function EmptyState({
  title,
  children,
  action,
  icon: Icon,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  icon?: LucideIcon;
}) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-dashed border-border bg-card p-3.5 shadow-sm sm:p-4">
      {Icon && (
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-primary">
          <Icon className="size-[18px]" aria-hidden="true" />
        </span>
      )}
      <div className="grid min-w-0 justify-items-start gap-0.5">
        <p className="text-sm font-semibold tracking-[-0.01em]">{title}</p>
        {children && (
          <p className="max-w-md text-[13px] leading-snug text-muted-foreground">{children}</p>
        )}
        {action && <div className="mt-2">{action}</div>}
      </div>
    </div>
  );
}

/**
 * Sources a grounded answer cited, exactly as the API returned them.
 * Renders nothing when there are no citations — never invents a source.
 * Only http(s) URLs become links; anything else is shown as plain text.
 */
export function CitationList({ citations }: { citations: Citation[] }) {
  if (citations.length === 0) return null;
  return (
    <div className="mt-1.5 border-t border-border/60 pt-1.5">
      <p className="text-xs font-medium text-muted-foreground">Sources</p>
      <ul className="mt-1 grid gap-1 text-xs text-muted-foreground">
        {citations.map((citation, i) => {
          const label = citationLabel(citation);
          const safeUrl = citation.url && /^https?:\/\//i.test(citation.url) ? citation.url : null;
          return (
            <li key={`${label}-${i}`} className="break-words">
              {safeUrl ? (
                <a
                  href={safeUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="rounded-sm text-primary underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {label}
                </a>
              ) : (
                label
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
