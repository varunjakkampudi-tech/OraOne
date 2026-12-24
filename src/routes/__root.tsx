import {
  Outlet,
  createRootRoute,
  useRouter,
  useRouterState,
  HeadContent,
  Scripts,
  type ErrorComponentProps,
} from "@tanstack/react-router";
import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { NavigationProgress, PageSkeleton } from "@/components/oraone/loading";
import { NotFoundState, OfflineBanner, ServerErrorState } from "@/components/oraone/system-states";
import { SITE_TAGLINE } from "@/lib/site";

// The workspace shell (sidebar, command dialog, Radix) is only needed under
// /app. Lazy-loading it keeps that code out of the initial bundle every
// public page pays for; SSR still renders it for workspace routes.
const WorkspaceShell = lazy(() =>
  import("@/components/oraone/shell").then((m) => ({ default: m.WorkspaceShell })),
);
import appCss from "../styles/app.css?url";

function NotFoundComponent() {
  return <NotFoundState />;
}

function ErrorComponent({ error, reset }: ErrorComponentProps) {
  const router = useRouter();
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <ServerErrorState
      onRetry={() => {
        router.invalidate();
        reset();
      }}
    />
  );
}

export const Route = createRootRoute({
  head: ({ matches }) => {
    // A not-found match renders NotFoundComponent under this root head, so
    // the 404 page gets its own title and noindex here instead of inheriting
    // the homepage title and description. Leaf routes override title and
    // description for themselves; private leaves also drop canonical/og:url
    // (see pageHead), and this root head deliberately sets no og:url for
    // them to inherit — public leaves supply their own.
    const notFound = matches.some((match) => match.status === "notFound" || match._notFound);
    // The signed-in studio is client-rendered (ssr: false on its layout
    // route), so its leaf head never reaches the server HTML. Without a
    // private default here, /studio and every studio page would serve the
    // homepage title and description with no robots tag. Leaf studio heads
    // still override title/description/robots after client navigation.
    const privateStudio = matches.some((match) => match.routeId.startsWith("/_authenticated"));
    const privateArea =
      privateStudio ||
      matches.some((match) =>
        /^\/(app|admin|auth|onboarding|reset-password)(\/|$)/.test(match.routeId),
      );
    const title = notFound
      ? "Page not found · OraOne"
      : privateStudio
        ? "OraOne Studio · OraOne"
        : SITE_TAGLINE;
    const description = notFound
      ? "The page you are looking for does not exist or has been moved."
      : privateStudio
        ? "Sign in to OraOne."
        : "OraOne is an AI front desk for Indian small businesses and startups: website chat that answers from your documents, cites sources and captures leads.";
    const socialDescription =
      notFound || privateStudio
        ? description
        : "An AI front desk for Indian small businesses: answers website visitors from your documents and captures leads into one inbox.";
    return {
      meta: [
        { charSet: "utf-8" },
        { name: "viewport", content: "width=device-width, initial-scale=1, viewport-fit=cover" },
        { title },
        ...(notFound || privateStudio ? [{ name: "robots", content: "noindex, follow" }] : []),
        {
          name: "description",
          content: description,
        },
        { name: "author", content: "OraOne" },
        { name: "theme-color", content: "#0f5c54" },
        { property: "og:site_name", content: "OraOne" },
        { property: "og:locale", content: "en_IN" },
        { property: "og:title", content: title },
        { property: "og:description", content: socialDescription },
        { property: "og:type", content: "website" },
        { property: "og:image", content: "https://oraone.in/og-image.png" },
        { property: "og:image:type", content: "image/png" },
        { property: "og:image:width", content: "1200" },
        { property: "og:image:height", content: "630" },
        {
          property: "og:image:alt",
          content: SITE_TAGLINE,
        },
        { name: "twitter:card", content: "summary_large_image" },
        { name: "twitter:title", content: title },
        { name: "twitter:description", content: socialDescription },
        { name: "twitter:image", content: "https://oraone.in/og-image.png" },
        { name: "twitter:image:alt", content: SITE_TAGLINE },
      ],
      links: [
        // Self-hosted variable fonts (public/fonts); no Google Fonts request.
        {
          rel: "preload",
          href: "/fonts/inter-var.woff2",
          as: "font",
          type: "font/woff2",
          crossOrigin: "anonymous",
        },
        { rel: "stylesheet", href: appCss },
        { rel: "icon", href: "/favicon.svg", type: "image/svg+xml" },
        { rel: "icon", href: "/favicon.png", type: "image/png", sizes: "64x64" },
        { rel: "manifest", href: "/manifest.webmanifest" },
      ],
      // Public structured data belongs on public pages only — never on
      // sign-in, studio, sample workspace, admin or the 404 page.
      scripts:
        notFound || privateArea
          ? []
          : [
              {
                type: "application/ld+json",
                children: JSON.stringify({
                  "@context": "https://schema.org",
                  "@graph": [
                    {
                      "@type": "Organization",
                      "@id": "https://oraone.in/#organization",
                      name: "OraOne",
                      url: "https://oraone.in/",
                      logo: "https://oraone.in/favicon.svg",
                      email: "founder@oraone.in",
                      areaServed: "IN",
                      knowsLanguage: "en-IN",
                      contactPoint: {
                        "@type": "ContactPoint",
                        email: "founder@oraone.in",
                        contactType: "customer support",
                      },
                    },
                    {
                      "@type": "WebSite",
                      "@id": "https://oraone.in/#website",
                      name: "OraOne",
                      url: "https://oraone.in/",
                      inLanguage: "en-IN",
                      publisher: { "@id": "https://oraone.in/#organization" },
                    },
                    {
                      "@type": "SoftwareApplication",
                      "@id": "https://oraone.in/#software",
                      name: "OraOne",
                      url: "https://oraone.in/",
                      applicationCategory: "BusinessApplication",
                      operatingSystem: "Web",
                      inLanguage: "en-IN",
                      description:
                        "AI front desk for Indian small businesses and startups: website chat that answers from your own documents, cites its sources and captures leads into one team inbox. WhatsApp and voice are roadmap.",
                      offers: {
                        "@type": "Offer",
                        price: "0",
                        priceCurrency: "INR",
                        description:
                          "Free beta. No payment details collected; paid pricing not yet announced.",
                      },
                      publisher: { "@id": "https://oraone.in/#organization" },
                    },
                  ],
                }),
              },
            ],
    };
  },
  shellComponent: RootShell,
  component: RootComponent,
  notFoundComponent: NotFoundComponent,
  errorComponent: ErrorComponent,
});

function RootShell({ children }: { children: ReactNode }) {
  return (
    <html lang="en-IN">
      <head>
        <HeadContent />
      </head>
      <body>
        {children}
        <Scripts />
      </body>
    </html>
  );
}

function RootComponent() {
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const workspace = pathname === "/app" || pathname.startsWith("/app/");
  const previousPathname = useRef(pathname);
  const [announcement, setAnnouncement] = useState("");

  // Client-side navigation otherwise leaves keyboard and screen-reader
  // focus on the link that was activated, on a page that no longer exists.
  // Move focus to the new page heading and announce the new title.
  useEffect(() => {
    // Never focus on initial load: only an actual pathname change counts
    // as navigation. Comparing pathnames (instead of a first-render flag)
    // also keeps effect re-runs for the same route — e.g. StrictMode's
    // double-invoked mount effects — from stealing focus on first paint.
    if (previousPathname.current === pathname) return;
    previousPathname.current = pathname;
    // The new route may still be lazy-loading when the pathname changes,
    // so retry briefly until its heading exists instead of focusing once
    // and giving up (focus then stayed on <body>).
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout>;
    let focused = false;
    // The previous page heading is still in the DOM when the pathname
    // changes; focusing it loses focus to <body> once the new route
    // renders. Wait for a different heading element (or give up after
    // a short grace period for routes that reuse the element).
    const staleHeading = document.querySelector<HTMLElement>("main h1, h1");
    const tryFocus = () => {
      const heading = document.querySelector<HTMLElement>("main h1, h1");
      const active = document.activeElement;
      const focusLostToBody = !active || active === document.body;
      // After the first focus, only reclaim focus if it fell back to
      // <body> — never override a user who tabbed or clicked elsewhere
      // while the route was still loading.
      if (
        heading &&
        (heading !== staleHeading || attempts > 10) &&
        (!focused || focusLostToBody) &&
        active !== heading
      ) {
        if (!heading.hasAttribute("tabindex")) heading.setAttribute("tabindex", "-1");
        heading.focus({ preventScroll: true });
        focused = true;
        setAnnouncement(document.title);
      }
      // Keep watching for the whole grace period even after focusing: a
      // lazy route can swap its heading element after the first focus,
      // dropping activeElement back to <body>. Re-focus the replacement
      // heading instead of leaving keyboard focus at the top of nowhere.
      if (attempts++ < 40) timer = setTimeout(tryFocus, 50);
    };
    const frame = requestAnimationFrame(tryFocus);
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(timer);
    };
  }, [pathname]);

  return (
    <>
      <div className="sr-only" role="status" aria-live="polite">
        {announcement}
      </div>
      <NavigationProgress />
      <OfflineBanner />
      {/* Required: nested routes render here. Removing <Outlet /> breaks all child routes. */}
      {workspace ? (
        <Suspense fallback={<PageSkeleton />}>
          <WorkspaceShell>
            <Outlet />
          </WorkspaceShell>
        </Suspense>
      ) : (
        <Outlet />
      )}
    </>
  );
}
