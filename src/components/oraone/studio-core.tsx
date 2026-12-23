import type { ReactNode } from "react";
import "./studio-core.css";

/** Scoped warm teal/marigold theme for studio core screens. */
export function OraCore({ children }: { children: ReactNode }) {
  return <div className="ora-core">{children}</div>;
}

export function LiveChip({ label = "Website chat live" }: { label?: string }) {
  return (
    <span className="ora-chip-live">
      <span className="size-1.5 rounded-full bg-[#0f5c54]" aria-hidden="true" />
      {label}
    </span>
  );
}

export function ComingSoonChip() {
  return <span className="ora-chip-soon">Coming soon</span>;
}

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;

/**
 * Weekly enquiry bars, Mon–Sun. Values are real counts supplied by the caller;
 * an all-zero week renders a flat baseline with an honest empty note instead
 * of invented heights. Labels sit in their own row and never overlap.
 */
export function WeeklyBars({ values, label }: { values: readonly number[]; label: string }) {
  const week = DAYS.map((day, i) => ({ day, value: Math.max(0, values[i] ?? 0) }));
  const peak = Math.max(...week.map((d) => d.value), 0);
  return (
    <div>
      <div className="ora-week" role="img" aria-label={label}>
        {week.map(({ day, value }) => (
          <div className="ora-week-col" key={day}>
            <div className="ora-week-track">
              <div
                className={`ora-week-bar${peak > 0 && value === peak ? " is-peak" : ""}`}
                style={{ height: peak > 0 ? `${Math.max(4, (value / peak) * 100)}%` : "3px" }}
              />
            </div>
            <span className="ora-week-label">{day}</span>
          </div>
        ))}
      </div>
      <table className="sr-only">
        <caption>{label}</caption>
        <tbody>
          {week.map(({ day, value }) => (
            <tr key={day}>
              <th scope="row">{day}</th>
              <td>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {peak === 0 && (
        <p className="mt-3 text-[13px] leading-snug text-muted-foreground">
          No enquiries counted this week yet. Bars appear here as website chats arrive.
        </p>
      )}
    </div>
  );
}
