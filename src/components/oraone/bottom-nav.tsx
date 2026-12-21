import { Link, useRouterState } from "@tanstack/react-router";
import { Ellipsis, type LucideIcon } from "lucide-react";

// Mobile 1 dashboard bottom navigation (selected design): white bar, hairline
// top border, small muted icon + label, indigo active item. Mobile and tablet
// only (below lg); desktop keeps the sidebar with the same theme/icons/font.
export type BottomNavItem = { label: string; to: string; icon: LucideIcon; exact?: boolean };

export function BottomNav({
  items,
  onMore,
  label,
  moreExpanded = false,
}: {
  items: BottomNavItem[];
  onMore: () => void;
  label: string;
  /** Whether the dialog/sheet opened by "More" is currently open. */
  moreExpanded?: boolean;
}) {
  const path = useRouterState({ select: (s) => s.location.pathname });
  const itemClass = (active: boolean) =>
    `flex min-h-14 flex-1 flex-col items-center justify-center gap-1 px-1 py-2 text-[11px] font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring ${
      active ? "text-primary" : "text-muted-foreground hover:text-foreground"
    }`;
  const anyItemActive = items.some((item) =>
    item.exact ? path === item.to : path.startsWith(item.to),
  );
  // "More" represents every destination not in the bar, so it reads as the
  // active item when none of the bar items match (and while its dialog is open).
  const moreActive = moreExpanded || !anyItemActive;
  return (
    <nav
      aria-label={label}
      className="fixed inset-x-0 bottom-0 z-40 flex border-t border-border bg-background pb-[env(safe-area-inset-bottom)] shadow-[0_-8px_24px_-16px_rgb(10_14_26/0.18)] lg:hidden"
    >
      {items.map((item) => {
        const active = item.exact ? path === item.to : path.startsWith(item.to);
        return (
          <Link
            key={item.to}
            to={item.to}
            aria-current={active ? "page" : undefined}
            className={itemClass(active)}
          >
            <span
              className={`grid place-items-center rounded-full px-3 py-0.5 ${active ? "bg-accent" : ""}`}
            >
              <item.icon className="size-5" aria-hidden="true" />
            </span>
            {item.label}
          </Link>
        );
      })}
      <button
        type="button"
        onClick={onMore}
        aria-haspopup="dialog"
        aria-expanded={moreExpanded}
        className={itemClass(moreActive)}
      >
        <span
          className={`grid place-items-center rounded-full px-3 py-0.5 ${moreActive ? "bg-accent" : ""}`}
        >
          <Ellipsis className="size-5" aria-hidden="true" />
        </span>
        More
      </button>
    </nav>
  );
}
