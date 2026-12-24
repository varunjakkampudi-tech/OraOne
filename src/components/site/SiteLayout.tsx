import { lazy, Suspense, useState, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { Menu } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FOOTER_GROUPS, LEGAL_LINKS } from "@/content/site/navigation";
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

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background">
      <div className={`${CONTAINER} flex h-16 items-center justify-between gap-4`}>
        <Link to="/" aria-label="OraOne home" className="shrink-0">
          <Brand />
        </Link>
        <nav aria-label="Main" className="hidden items-center gap-1 lg:flex">
          {[
            { label: "Product", to: "/products/ai-chat" },
            { label: "Use cases", to: "/solutions" },
            { label: "How it works", to: "/docs/getting-started" },
            { label: "Pricing", to: "/pricing" },
          ].map((item) => (
            <Link
              key={item.to}
              to={item.to}
              activeProps={{
                className:
                  "font-semibold text-brand-strong underline decoration-2 underline-offset-8",
              }}
              className={`flex min-h-11 items-center rounded-lg px-3 py-2 ${TYPE.small} font-medium text-foreground/80 hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring`}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="flex items-center gap-2">
          <Button asChild variant="ghost" className="hidden min-h-11 sm:inline-flex lg:min-h-10">
            <Link to={SIGN_IN_CTA.to}>{SIGN_IN_CTA.label}</Link>
          </Button>
          <Button
            asChild
            className="hidden min-h-11 px-3.5 text-sm min-[360px]:inline-flex lg:min-h-9"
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
        className={`${CONTAINER} grid grid-cols-2 gap-x-6 gap-y-8 py-10 md:grid-cols-4 md:py-12 lg:grid-cols-6`}
      >
        <div className="col-span-2 md:col-span-4 lg:col-span-2">
          <Brand />
          <p className={`mt-4 max-w-sm ${TYPE.small} text-muted-foreground`}>
            AI front desk for Indian local businesses. Website chat is live today in free beta;
            WhatsApp, voice calls and Telugu are coming soon.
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
            <ul className="mt-2 grid sm:mt-3">
              {group.links.map((item) => (
                <li key={item.to + item.label}>
                  <Link
                    to={item.to}
                    className={`inline-flex min-h-11 items-center ${TYPE.small} text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring`}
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
                className="inline-flex min-h-11 items-center hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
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
