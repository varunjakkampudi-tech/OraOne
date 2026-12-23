import { Link, useRouterState } from "@tanstack/react-router";
import { Ellipsis, type LucideIcon } from "lucide-react";

// Mobile 1 dashboard bottom navigation (selected design): white bar, hairline
// top border, small muted icon + label, deep-teal active item with a marigold marker. Mobile and tablet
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
    `flex min-h-14 min-w-0 flex-1 touch-manipulation select-none flex-col items-center justify-center gap-0.5 px-1 py-1.5 text-[11px] leading-none outline-none transition-colors [-webkit-tap-highlight-color:transparent] focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring sm:w-28 sm:flex-none md:w-32 ${active ? "font-semibold" : "font-medium"} ${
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
      className="fixed inset-x-0 bottom-0 z-40 flex border-t border-border bg-card pr-[env(safe-area-inset-right)] pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)] shadow-[0_-8px_24px_-16px_rgb(10_14_26/0.18)] sm:justify-center lg:hidden"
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
              className={`grid h-7 w-12 place-items-center rounded-full transition-colors ${active ? "bg-accent" : "bg-transparent"}`}
            >
              <item.icon className="size-[22px] shrink-0" aria-hidden="true" />
            </span>
            <span className="max-w-full truncate">{item.label}</span>
            <span
              aria-hidden="true"
              className={`h-0.5 w-4 rounded-full ${active ? "bg-marigold" : "bg-transparent"}`}
            />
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
          className={`grid h-7 w-12 place-items-center rounded-full transition-colors ${moreActive ? "bg-accent" : "bg-transparent"}`}
        >
          <Ellipsis className="size-[22px] shrink-0" aria-hidden="true" />
        </span>
        <span className="max-w-full truncate">More</span>
        <span
          aria-hidden="true"
          className={`h-0.5 w-4 rounded-full ${moreActive ? "bg-marigold" : "bg-transparent"}`}
        />
      </button>
    </nav>
  );
}
