import { readFileSync } from "node:fs";
import { fileURLToPath, URL } from "node:url";
import { defineConfig, loadEnv } from "vite";
import tailwindcss from "@tailwindcss/vite";
import tsConfigPaths from "vite-tsconfig-paths";
import { tanstackStart } from "@tanstack/react-start/plugin/vite";
import { nitro } from "nitro/vite";
import viteReact from "@vitejs/plugin-react";

// GitHub Pages live UI preview (frontend only, demo/sample data, no backend):
// PAGES_PREVIEW=1 bun run build  ->  prerendered static pages at the custom
// domain root (oraone.in/). Every known non-dynamic route gets its own
// HTML file with its own title/robots/canonical tags; 404.html is only
// the fallback for truly unknown paths.
const pagesPreview = process.env["PAGES_PREVIEW"] === "1";

// Every known non-dynamic route gets its own prerendered HTML so deep
// links return 200 with that route's own title/robots instead of the
// homepage shell with a 404. Legal drafts and private/sample/auth routes
// already emit noindex (and no canonical) from pageHead; only truly
// unknown paths fall back to 404.html. Admin and studio routes stay out:
// they are never linked publicly and must not be baked into the static
// preview (the studio is client-rendered behind sign-in).
const routeManifest = JSON.parse(
  readFileSync(fileURLToPath(new URL("./src/lib/route-manifest.json", import.meta.url)), "utf-8"),
) as Array<{ path: string; family: string }>;
const prerenderPaths = [
  ...new Set(
    routeManifest
      .filter(
        (route) =>
          route.family !== "admin" && route.family !== "studio" && !route.path.includes("$"),
      )
      .map((route) => route.path),
  ),
];

/** Backend origin used by the development server and the preview server. */
const apiTarget = process.env["API_PROXY_TARGET"] ?? "http://localhost:8000";

/**
 * Same-origin `/api` proxy. The browser always talks to the web origin, so
 * session cookies behave in development, preview and production alike.
 */
const apiProxy = {
  "/api": {
    target: apiTarget,
    changeOrigin: false,
  },
};

const srcDir = fileURLToPath(new URL("./src", import.meta.url));

export default defineConfig(({ command, mode }) => {
  // Expose only VITE_* variables to client code, as import.meta.env.<NAME>.
  const clientEnv = loadEnv(mode, process.cwd(), "VITE_");
  // Everything under VITE_ is inlined into the public browser bundle.
  // Refuse to build when a secret-shaped name appears there, so a
  // misnamed server credential can never ship to every visitor.
  const secretNamed = Object.keys(clientEnv).filter((key) =>
    /(SECRET|TOKEN|PASSWORD|PRIVATE|API_KEY|CREDENTIAL)/.test(key),
  );
  if (secretNamed.length > 0) {
    throw new Error(
      `Refusing to build: ${secretNamed.join(", ")} would be inlined into ` +
        "the public client bundle. Server credentials belong in the " +
        "backend environment only, never in a VITE_ variable.",
    );
  }
  const envDefine = Object.fromEntries(
    Object.entries(clientEnv).map(([key, value]) => [
      `import.meta.env.${key}`,
      JSON.stringify(value),
    ]),
  );

  return {
    // Root base for both production and the Pages preview. The preview must
    // never claim the production domain (no public/CNAME); production is
    // served from the server, not GitHub Pages.
    base: "/",
    define: envDefine,
    // Never publish source maps: they would hand every visitor the full
    // client source layout. This is Vite's default; pinning it here keeps
    // a future config edit from enabling maps by accident.
    build: { sourcemap: false },
    resolve: {
      alias: { "@": srcDir },
      dedupe: [
        "react",
        "react-dom",
        "react/jsx-runtime",
        "react/jsx-dev-runtime",
        "@tanstack/react-query",
        "@tanstack/query-core",
      ],
    },
    optimizeDeps: {
      include: [
        "react",
        "react-dom",
        "react-dom/client",
        "react/jsx-runtime",
        "react/jsx-dev-runtime",
      ],
    },
    plugins: [
      tailwindcss(),
      tsConfigPaths({ projects: ["./tsconfig.json"] }),
      // src/server.ts is the SSR error wrapper and the server entry point.
      tanstackStart({
        importProtection: {
          behavior: "error",
          client: {
            files: ["**/server/**"],
            specifiers: ["server-only"],
          },
        },
        server: { entry: "server" },
        ...(pagesPreview
          ? {
              prerender: {
                enabled: true,
                autoStaticPathsDiscovery: false,
                failOnError: true,
              },
              pages: prerenderPaths.map((path) => ({
                path,
                prerender: { enabled: true, autoSubfolderIndex: true, retryCount: 2 },
              })),
            }
          : {}),
      }),
      // The production preset comes from NITRO_PRESET (frontend.Dockerfile sets node-server).
      // Pre-compress public assets (JS/CSS/font) so the frontend serves
      // brotli/gzip itself; Caddy in front then passes the encoded response
      // through instead of compressing on the fly, and a direct frontend
      // port is no longer served uncompressed.
      ...(command === "build" && !pagesPreview
        ? [nitro({ compressPublicAssets: { gzip: true, brotli: true } })]
        : []),
      viteReact(),
    ],
    server: { proxy: apiProxy },
    preview: { proxy: apiProxy },
  };
});
