import {
  Outlet,
  Link,
  createRootRoute,
  useRouter,
  useRouterState,
  HeadContent,
  Scripts,
  type ErrorComponentProps,
} from "@tanstack/react-router";
import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { NavigationProgress, PageSkeleton } from "@/components/oraone/loading";
import { SITE_TAGLINE } from "@/lib/site";

// The workspace shell (sidebar, command dialog, Radix) is only needed under
// /app. Lazy-loading it keeps that code out of the initial bundle every
// public page pays for; SSR still renders it for workspace routes.
const WorkspaceShell = lazy(() =>
  import("@/components/oraone/shell").then((m) => ({ default: m.WorkspaceShell })),
);
import appCss from "../styles/app.css?url";

function NotFoundComponent() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="max-w-md text-center">
        <h1 className="text-7xl font-bold text-foreground">404</h1>
        <h2 className="mt-4 text-xl font-semibold text-foreground">Page not found</h2>
        <p className="mt-2 text-sm text-muted-foreground">
          The page you're looking for doesn't exist or has been moved.
        </p>
        <div className="mt-6">
          <Link
            to="/"
            className="inline-flex items-center justify-center rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90"
          >
            Go home
          </Link>
        </div>
      </div>
    </div>
  );
}

function ErrorComponent({ error, reset }: ErrorComponentProps) {
  const router = useRouter();
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="max-w-md text-center">
        <h1 className="text-xl font-semibold tracking-tight text-foreground">
          This page didn't load
        </h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Something went wrong on our end. You can try refreshing or head back home.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-2">
          <button
            onClick={() => {
              router.invalidate();
              reset();
            }}
            className="inline-flex items-center justify-center rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90"
          >
            Try again
          </button>
          <a
            href="/"
            className="inline-flex items-center justify-center rounded-md border border-input bg-background px-4 py-2 text-sm font-medium text-foreground transition-colors hover:bg-accent"
          >
            Go home
          </a>
        </div>
      </div>
    </div>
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
    const title = notFound ? "Page not found · OraOne" : SITE_TAGLINE;
    const description = notFound
      ? "The page you are looking for does not exist or has been moved."
      : "OraOne is an AI front desk for Indian small businesses and startups: website chat that answers from your documents, cites sources and captures leads.";
    return {
      meta: [
        { charSet: "utf-8" },
        { name: "viewport", content: "width=device-width, initial-scale=1, viewport-fit=cover" },
        { title },
        ...(notFound ? [{ name: "robots", content: "noindex, follow" }] : []),
        {
          name: "description",
          content: description,
        },
        { name: "author", content: "OraOne" },
        { name: "theme-color", content: "#ffffff" },
        { property: "og:site_name", content: "OraOne" },
        { property: "og:locale", content: "en_IN" },
        { property: "og:title", content: title },
        {
          property: "og:description",
          content: notFound
            ? description
            : "An AI front desk for Indian small businesses: answers website visitors from your documents and captures leads into one inbox.",
        },
        { property: "og:type", content: "website" },
        { property: "og:image", content: "https://oraone.in/og-image.png" },
        { property: "og:image:width", content: "1200" },
        { property: "og:image:height", content: "630" },
        {
          property: "og:image:alt",
          content: SITE_TAGLINE,
        },
        { name: "twitter:card", content: "summary_large_image" },
        { name: "twitter:title", content: title },
        {
          name: "twitter:description",
          content: notFound
            ? description
            : "An AI front desk for Indian small businesses: answers website visitors from your documents and captures leads into one inbox.",
        },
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
      scripts: [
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
  const firstRender = useRef(true);
  const [announcement, setAnnouncement] = useState("");

  // Client-side navigation otherwise leaves keyboard and screen-reader
  // focus on the link that was activated, on a page that no longer exists.
  // Move focus to the new page heading and announce the new title.
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    // The new route may still be lazy-loading when the pathname changes,
    // so retry briefly until its heading exists instead of focusing once
    // and giving up (focus then stayed on <body>).
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout>;
    // The previous page heading is still in the DOM when the pathname
    // changes; focusing it loses focus to <body> once the new route
    // renders. Wait for a different heading element (or give up after
    // a short grace period for routes that reuse the element).
    const staleHeading = document.querySelector<HTMLElement>("main h1, h1");
    const tryFocus = () => {
      const heading = document.querySelector<HTMLElement>("main h1, h1");
      if (heading && (heading !== staleHeading || attempts > 10)) {
        if (!heading.hasAttribute("tabindex")) heading.setAttribute("tabindex", "-1");
        heading.focus({ preventScroll: true });
        setAnnouncement(document.title);
        return;
      }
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
