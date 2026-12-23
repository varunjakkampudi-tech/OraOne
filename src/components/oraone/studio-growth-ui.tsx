import type { ReactNode } from "react";
import { ArrowRight, BellRing, Clock3, type LucideIcon } from "lucide-react";
import { Link } from "@tanstack/react-router";

// Stream D (Studio growth + settings) design layer, matching the approved
// Stitch boards: deep teal #0F5C54, marigold #E8A33D sparingly, warm
// off-white #FAF7F2 canvas, white cards, warm hairline #E7E0D4, mint
// #E3F0EC surfaces, charcoal ink #1C2420. Scoped to .ora-growth so no
// global stylesheet or other stream's screens are touched.

const SCOPED_CSS = `
.ora-growth{--g-teal:#0F5C54;--g-teal-dark:#0B4741;--g-marigold:#E8A33D;--g-cream:#FAF7F2;--g-ink:#1C2420;--g-line:#E7E0D4;--g-mint:#E3F0EC;--g-peach:#FBEEDD;color:var(--g-ink);font-family:Inter,system-ui,-apple-system,"Segoe UI",sans-serif}
.ora-growth h1,.ora-growth h2,.ora-growth h3{font-family:"Plus Jakarta Sans",Inter,system-ui,sans-serif;letter-spacing:-.02em;color:var(--g-ink)}
.ora-growth h1{font-size:26px;line-height:1.15;font-weight:700}
@media(max-width:640px){.ora-growth h1{font-size:22px}}
.ora-growth .bg-primary{background-color:var(--g-teal)!important}
.ora-growth .bg-primary:hover{background-color:var(--g-teal-dark)!important}
.ora-growth .text-primary{color:var(--g-teal)!important}
.ora-growth .border-primary{border-color:var(--g-teal)!important}
.ora-growth .bg-accent{background-color:var(--g-mint)!important}
.ora-growth .text-accent-foreground{color:var(--g-teal-dark)!important}
.ora-growth .bg-muted{background-color:#F3EEE5!important}
.ora-growth .bg-card{background-color:#fff!important}
.ora-growth .bg-background{background-color:#fff!important}
.ora-growth .border-border,.ora-growth .border-input{border-color:var(--g-line)!important}
.ora-growth .text-muted-foreground{color:#5C665F!important}
.ora-growth .text-foreground{color:var(--g-ink)!important}
.ora-growth button,.ora-growth a{border-radius:10px}
.ora-growth input,.ora-growth select,.ora-growth textarea{border-color:var(--g-line);border-radius:10px;background:#fff}
.ora-growth input:focus,.ora-growth select:focus,.ora-growth textarea:focus{outline:2px solid rgba(15,92,84,.35);outline-offset:1px}
.ora-growth .shadow-sm{box-shadow:0 1px 2px rgba(28,36,32,.05),0 4px 14px rgba(28,36,32,.04)!important}
.ora-growth [role="switch"][data-state="checked"]{background-color:var(--g-teal)!important}
.ora-growth ::selection{background:var(--g-mint)}

.ora-growth .page-content{background:transparent!important;padding:0!important}
.ora-growth .breadcrumb{color:#8A7F6A!important;letter-spacing:.08em}
.ora-growth .page-heading p,.ora-growth .muted-copy{color:#5C665F!important}
.ora-growth .page-tabs{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 14px}
.ora-growth .page-tabs a{border:1px solid var(--g-line);background:#fff;color:var(--g-ink);padding:8px 14px;border-radius:999px;font-size:13px;font-weight:600;text-decoration:none;min-height:40px;display:inline-flex;align-items:center}
.ora-growth .page-tabs a.tab-active{background:var(--g-teal);border-color:var(--g-teal);color:#fff}
.ora-growth .detail-section,.ora-growth .feature-item,.ora-growth .product-card,.ora-growth .integration-card,.ora-growth .settings-form,.ora-growth .billing-overview,.ora-growth .analytics-bars,.ora-growth .empty-state,.ora-growth .data-table,.ora-growth .activity-feed,.ora-growth .search-results{background:#fff!important;border:1px solid var(--g-line)!important;border-radius:16px!important;box-shadow:0 1px 2px rgba(28,36,32,.05),0 4px 14px rgba(28,36,32,.04)}
.ora-growth .detail-section,.ora-growth .feature-item,.ora-growth .settings-form,.ora-growth .billing-overview,.ora-growth .analytics-bars{padding:20px!important}
.ora-growth .detail-section>h2:first-child,.ora-growth .settings-form>h2{margin-top:0}
@media(max-width:640px){.ora-growth .detail-section,.ora-growth .feature-item,.ora-growth .settings-form,.ora-growth .billing-overview,.ora-growth .analytics-bars{padding:16px!important}}
.ora-growth .analytics-metrics>*{background:#fff;border:1px solid var(--g-line);border-radius:16px}
.ora-growth .bar-pair i:first-child,.ora-growth .legend-blue{background:var(--g-teal)!important}
.ora-growth .bar-pair i:last-child,.ora-growth .legend-cyan{background:var(--g-marigold)!important}
.ora-growth .status-pill{background:var(--g-mint)!important;color:var(--g-teal-dark)!important;border-radius:999px;padding:3px 10px;font-size:12px;font-weight:600}
.ora-growth .status-pill.planned,.ora-growth .status-pill.is-planned{background:var(--g-peach)!important;color:#8A5A12!important}
.ora-growth .service-notice,.ora-growth .review-notice{background:var(--g-mint)!important;border:1px solid #CBE0D6!important;color:var(--g-teal-dark)!important;border-radius:12px}
.ora-growth .search-field{background:#fff!important;border:1px solid var(--g-line)!important;border-radius:12px}
.ora-growth .search-result-row,.ora-growth .activity-row,.ora-growth .table-row,.ora-growth .topic-row,.ora-growth .checklist-row{border-color:var(--g-line)!important}
.ora-growth .avatar{background:var(--g-peach)!important;color:#8A5A12!important}
.ora-growth .eyebrow{color:var(--g-teal)!important;letter-spacing:.08em}
.ora-growth .sample-label{background:var(--g-peach);color:#8A5A12;border-radius:999px;padding:3px 10px;font-size:12px;font-weight:600}
.ora-growth .activity-icon,.ora-growth .assistant-icon{background:var(--g-mint)!important;color:var(--g-teal)!important}
@media(prefers-reduced-motion:reduce){.ora-growth *{animation-duration:.01ms!important;transition-duration:.01ms!important}}
`;

export function GrowthPage({ children }: { children: ReactNode }) {
  return (
    <div className="ora-growth rounded-2xl bg-[#FAF7F2] px-3 py-4 sm:px-5 sm:py-5">
      <style>{SCOPED_CSS}</style>
      <div className="grid gap-4">{children}</div>
    </div>
  );
}

export type GrowthChipKind = "live" | "soon" | "new" | "neutral" | "attention";

const CHIP_CLASS: Record<GrowthChipKind, string> = {
  live: "bg-[#CDEEDD] text-[#0B4741]",
  soon: "bg-[#FBEEDD] text-[#8A5A12]",
  new: "bg-[#E3F0EC] text-[#0F5C54]",
  neutral: "bg-[#F3EEE5] text-[#5C665F]",
  attention: "bg-[#FBEEDD] text-[#8A5A12]",
};

export function GrowthChip({
  kind = "neutral",
  children,
}: {
  kind?: GrowthChipKind;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${CHIP_CLASS[kind]}`}
    >
      {kind === "live" && (
        <span className="size-1.5 rounded-full bg-[#0F5C54]" aria-hidden="true" />
      )}
      {children}
    </span>
  );
}

export function GrowthCard({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`rounded-2xl border border-[#E7E0D4] bg-white p-4 shadow-[0_1px_2px_rgba(28,36,32,.05),0_4px_14px_rgba(28,36,32,.04)] sm:p-5 ${className}`}
    >
      {children}
    </section>
  );
}

export function GrowthStat({
  label,
  value,
  hint,
  icon: Icon,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon?: LucideIcon;
}) {
  return (
    <div className="rounded-2xl border border-[#E7E0D4] bg-white p-4 shadow-[0_1px_2px_rgba(28,36,32,.05)]">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[13px] font-medium text-[#5C665F]">{label}</p>
        {Icon && (
          <span className="grid size-8 place-items-center rounded-lg bg-[#E3F0EC] text-[#0F5C54]">
            <Icon className="size-4" aria-hidden="true" />
          </span>
        )}
      </div>
      <p className="mt-1 text-2xl font-bold tracking-tight text-[#1C2420]">{value}</p>
      {hint && <p className="mt-0.5 text-[13px] text-[#5C665F]">{hint}</p>}
    </div>
  );
}

/** Honest roadmap card: never presented as live. */
export function ComingSoonCard({
  title,
  description,
  waitlistTo,
}: {
  title: string;
  description: string;
  waitlistTo?: string;
}) {
  return (
    <GrowthCard>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 className="text-lg font-bold">{title}</h2>
        <GrowthChip kind="soon">Coming soon</GrowthChip>
      </div>
      <p className="mt-1 text-sm leading-relaxed text-[#5C665F]">{description}</p>
      <p className="mt-3 flex items-start gap-2 rounded-xl border border-[#F0DDBE] bg-[#FBEEDD] px-3 py-2.5 text-sm text-[#6B4A10]">
        <Clock3 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span>Currently on our roadmap. Website AI chat and lead capture are live today.</span>
      </p>
      {waitlistTo && (
        <Link
          to={waitlistTo as never}
          className="mt-4 flex min-h-11 items-center justify-center gap-2 rounded-[10px] bg-[#0F5C54] px-4 text-sm font-semibold text-white transition-colors hover:bg-[#0B4741] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54]"
        >
          <BellRing className="size-4" aria-hidden="true" /> Join waitlist
        </Link>
      )}
    </GrowthCard>
  );
}

export function GrowthEmpty({
  title,
  description,
  actionLabel,
  actionTo,
  icon: Icon,
}: {
  title: string;
  description: string;
  actionLabel?: string;
  actionTo?: string;
  icon?: LucideIcon;
}) {
  return (
    <div className="grid justify-items-start gap-2 rounded-2xl border border-dashed border-[#D8CFBE] bg-white p-5">
      {Icon && (
        <span className="grid size-10 place-items-center rounded-xl bg-[#E3F0EC] text-[#0F5C54]">
          <Icon className="size-5" aria-hidden="true" />
        </span>
      )}
      <p className="font-semibold text-[#1C2420]">{title}</p>
      <p className="max-w-md text-sm leading-relaxed text-[#5C665F]">{description}</p>
      {actionLabel && actionTo && (
        <Link
          to={actionTo as never}
          className="mt-1 inline-flex min-h-11 items-center gap-2 rounded-[10px] bg-[#0F5C54] px-4 text-sm font-semibold text-white hover:bg-[#0B4741]"
        >
          {actionLabel} <ArrowRight className="size-4" aria-hidden="true" />
        </Link>
      )}
    </div>
  );
}

export function GrowthSkeleton({ label, rows = 3 }: { label: string; rows?: number }) {
  return (
    <div role="status" aria-label={label} className="grid gap-3">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, i) => (
        <div
          key={i}
          aria-hidden="true"
          className="animate-pulse rounded-2xl border border-[#E7E0D4] bg-white p-4"
        >
          <div className="h-4 w-1/3 rounded bg-[#EDE6D8]" />
          <div className="mt-3 h-3 w-2/3 rounded bg-[#F3EEE5]" />
          <div className="mt-2 h-3 w-1/2 rounded bg-[#F3EEE5]" />
        </div>
      ))}
    </div>
  );
}

export const TEAL_BUTTON =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-[10px] bg-[#0F5C54] px-4 text-sm font-semibold text-white transition-colors hover:bg-[#0B4741] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54] disabled:cursor-not-allowed disabled:opacity-60";
export const WHITE_BUTTON =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-[10px] border border-[#E7E0D4] bg-white px-4 text-sm font-semibold text-[#1C2420] transition-colors hover:bg-[#FAF7F2] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54]";
