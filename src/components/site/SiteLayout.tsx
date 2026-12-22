import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { ChevronDown, Menu } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  FOOTER_GROUPS,
  LEGAL_LINKS,
  PRODUCT_LINKS,
  SOLUTION_LINKS,
  TOP_LINKS,
} from "@/content/site/navigation";
import type { Link as SiteLink } from "@/content/site/types";
import { CONTAINER, CONTACT_EMAIL, PRIMARY_CTA, SIGN_IN_CTA, TYPE } from "./layout";
import { Brand } from "./Brand";

// Loaded on first tap of the hamburger so the Radix dialog code stays out of
// the initial bundle; the placeholder button below is replaced by the real
// dialog trigger once the chunk arrives, opening immediately.
const MobileMenu = lazy(() => import("./MobileMenu").then((m) => ({ default: m.MobileMenu })));

function MobileMenuButton() {
  const [requested, setRequested] = useState(false);
  const trigger = (
    <Button
      variant="ghost"
      size="icon"
      className="size-11 lg:hidden"
      aria-label="Open menu"
      aria-haspopup="dialog"
      aria-expanded={false}
      onClick={() => setRequested(true)}
    >
      <Menu className="size-6" aria-hidden="true" />
    </Button>
  );
  if (!requested) return trigger;
  return (
    <Suspense fallback={trigger}>
      <MobileMenu initialOpen />
    </Suspense>
  );
}

// The shell shared by every public page. The header, every section and the footer use
// the same container, so all content starts at the logo's left edge.

function MenuDisclosure({ label, items }: { label: string; items: SiteLink[] }) {
  return (
    <details className="group relative">
      <summary
        className={`flex min-h-11 cursor-pointer list-none items-center gap-1 rounded-lg px-3 py-2 ${TYPE.small} font-medium text-foreground/80 hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden`}
      >
        {label}
        <ChevronDown
          className="size-4 transition-transform group-open:rotate-180"
          aria-hidden="true"
        />
      </summary>
      <div className="absolute left-0 top-full z-30 mt-2 grid w-80 gap-1 rounded-xl border border-border bg-background p-2 shadow-lg">
        {items.map((item) => (
          <Link
            key={item.to + item.label}
            to={item.to}
            onClick={(event) => event.currentTarget.closest("details")?.removeAttribute("open")}
            className={`rounded-lg px-3 py-2.5 ${TYPE.small} hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring`}
          >
            {item.label}
          </Link>
        ))}
      </div>
    </details>
  );
}

export function SiteHeader() {
  const navRef = useRef<HTMLElement>(null);
  // Native <details> menus: keep only one open, and close on Escape or an
  // outside pointer press (details alone does neither).
  useEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    const menus = () => Array.from(nav.querySelectorAll("details"));
    const onToggle = (event: Event) => {
      const opened = event.target;
      if (!(opened instanceof HTMLDetailsElement) || !opened.open) return;
      menus().forEach((menu) => {
        if (menu !== opened) menu.removeAttribute("open");
      });
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const open = menus().find((menu) => menu.open);
      if (!open) return;
      const focusInside = open.contains(document.activeElement);
      open.removeAttribute("open");
      if (focusInside) open.querySelector("summary")?.focus();
    };
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Element && event.target.closest("details")) return;
      menus().forEach((menu) => menu.removeAttribute("open"));
    };
    nav.addEventListener("toggle", onToggle, true);
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      nav.removeEventListener("toggle", onToggle, true);
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, []);
  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background">
      <div className={`${CONTAINER} flex h-16 items-center justify-between gap-4`}>
        <Link to="/" aria-label="OraOne home" className="shrink-0">
          <Brand />
        </Link>
        <nav ref={navRef} aria-label="Main" className="hidden items-center gap-1 lg:flex">
          <MenuDisclosure label="Products" items={PRODUCT_LINKS} />
          <MenuDisclosure label="Solutions" items={SOLUTION_LINKS} />
          {TOP_LINKS.map((item) => (
            <Link
              key={item.to}
              to={item.to}
              className={`flex min-h-11 items-center rounded-lg px-3 py-2 ${TYPE.small} font-medium text-foreground/80 hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring`}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="flex items-center gap-2">
          <Button asChild variant="ghost" className="hidden h-10 sm:inline-flex">
            <Link to={SIGN_IN_CTA.to}>{SIGN_IN_CTA.label}</Link>
          </Button>
          <Button
            asChild
            className="hidden h-11 px-3 text-sm min-[360px]:inline-flex sm:h-10 sm:px-4 sm:text-base"
          >
            <Link to={PRIMARY_CTA.to}>{PRIMARY_CTA.label}</Link>
          </Button>
          <MobileMenuButton />
        </div>
      </div>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="border-t border-border bg-background">
      <div
        className={`${CONTAINER} grid grid-cols-2 gap-x-6 gap-y-8 py-10 md:py-12 lg:grid-cols-6`}
      >
        <div className="col-span-2 lg:col-span-2">
          <Brand />
          <p className={`mt-4 max-w-sm ${TYPE.small} text-muted-foreground`}>
            A website AI chat assistant trained on your business documents, with lead capture and a
            team inbox. Free while in beta. WhatsApp and voice are on the roadmap; Telugu is
            experimental in the beta.
          </p>
          <p className={`mt-4 ${TYPE.small}`}>
            <a
              href={`mailto:${CONTACT_EMAIL}`}
              className="font-medium text-brand-strong underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {CONTACT_EMAIL}
            </a>
          </p>
        </div>
        {FOOTER_GROUPS.map((group) => (
          <nav key={group.title} aria-label={group.title}>
            <p className="text-sm font-semibold">{group.title}</p>
            <ul className="mt-3 grid gap-1 sm:mt-4 sm:gap-3">
              {group.links.map((item) => (
                <li key={item.to + item.label}>
                  <Link
                    to={item.to}
                    className={`inline-flex min-h-10 items-center lg:min-h-11 ${TYPE.small} text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring`}
                  >
                    {item.label}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </div>
      <div className="border-t border-border">
        <div
          className={`${CONTAINER} grid grid-cols-1 gap-x-6 gap-y-2 py-6 text-sm text-muted-foreground sm:flex sm:flex-wrap sm:items-center sm:justify-between sm:gap-4`}
        >
          <p>© 2026 OraOne. All rights reserved.</p>
          <nav aria-label="Legal" className="flex flex-wrap gap-x-5 gap-y-2">
            {LEGAL_LINKS.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className="inline-flex min-h-10 items-center lg:min-h-11 hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                {item.label}
              </Link>
            ))}
          </nav>
        </div>
      </div>
    </footer>
  );
}

export function SiteLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col bg-background text-foreground">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-background focus:px-4 focus:py-2 focus:shadow-lg"
      >
        Skip to content
      </a>
      <SiteHeader />
      <main id="main" className="flex-1">
        {children}
      </main>
      <SiteFooter />
    </div>
  );
}
