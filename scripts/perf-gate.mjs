#!/usr/bin/env node
/**
 * Performance budget gate for the public site (no extra dependencies).
 *
 * This is NOT Lighthouse and does not produce a Lighthouse score. It uses
 * the Playwright Chromium already in devDependencies to load each route at
 * a phone viewport and measures what a visitor actually pays:
 *   - LCP (largest-contentful-paint), CLS (layout-shift, input-excluded)
 *   - long-task time (sum of longtask durations past 50ms, a TBT proxy)
 *   - transferred bytes + request count (Resource Timing transferSize)
 * Budgets live in perf-budgets.json; any breach exits non-zero.
 *
 * Usage (against a running server — use a production preview, not dev,
 * for numbers that mean anything):
 *   bun run build && bunx vite preview --port 4173 &
 *   node scripts/perf-gate.mjs --base-url http://localhost:4173
 *   node scripts/perf-gate.mjs --base-url https://oraone.in --json perf.json
 */
import { readFileSync, writeFileSync } from "node:fs";
import { chromium } from "@playwright/test";

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(name);
  return i >= 0 ? args[i + 1] : fallback;
};
const baseUrl = (opt("--base-url", "http://localhost:4173") || "").replace(/\/$/, "");
const budgetsPath = opt("--budgets", "perf-budgets.json");
const jsonOut = opt("--json", null);
const budgets = JSON.parse(readFileSync(budgetsPath, "utf8"));
const routes = opt("--routes", null)?.split(",") ?? budgets.routes;

const OBSERVER = `
  window.__perf = { lcp: 0, cls: 0, longTaskMs: 0 };
  new PerformanceObserver((list) => {
    for (const e of list.getEntries()) window.__perf.lcp = Math.max(window.__perf.lcp, e.startTime);
  }).observe({ type: "largest-contentful-paint", buffered: true });
  new PerformanceObserver((list) => {
    for (const e of list.getEntries()) if (!e.hadRecentInput) window.__perf.cls += e.value;
  }).observe({ type: "layout-shift", buffered: true });
  try {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries())
        window.__perf.longTaskMs += Math.max(0, e.duration - 50);
    }).observe({ type: "longtask", buffered: true });
  } catch {}
`;

async function measure(browser, route) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
  });
  const page = await context.newPage();
  await page.addInitScript(OBSERVER);
  const started = Date.now();
  const response = await page.goto(baseUrl + route, { waitUntil: "load", timeout: 60_000 });
  await page.waitForTimeout(2_500); // let LCP/CLS settle; lazy media below fold stays unloaded
  const metrics = await page.evaluate(() => {
    const resources = performance.getEntriesByType("resource");
    const nav = performance.getEntriesByType("navigation")[0];
    return {
      lcpMs: Math.round(window.__perf.lcp),
      cls: Number(window.__perf.cls.toFixed(4)),
      longTaskMs: Math.round(window.__perf.longTaskMs),
      transferBytes:
        resources.reduce((sum, r) => sum + (r.transferSize || 0), 0) + (nav?.transferSize || 0),
      requests: resources.length + 1,
      domContentLoadedMs: Math.round(nav?.domContentLoadedEventEnd || 0),
    };
  });
  await context.close();
  return { route, status: response?.status() ?? 0, wallMs: Date.now() - started, ...metrics };
}

const browser = await chromium.launch();
const results = [];
let failed = false;
try {
  for (const route of routes) {
    const r = await measure(browser, route);
    const breaches = [];
    if (r.status !== 200) breaches.push(`status ${r.status}`);
    for (const [key, budgetKey] of [
      ["lcpMs", "lcpMs"],
      ["cls", "cls"],
      ["longTaskMs", "longTaskMs"],
      ["transferBytes", "transferBytes"],
      ["requests", "requests"],
    ]) {
      if (r[key] > budgets.limits[budgetKey])
        breaches.push(`${key} ${r[key]} > budget ${budgets.limits[budgetKey]}`);
    }
    if (breaches.length) failed = true;
    results.push({ ...r, breaches });
    console.log(
      `${breaches.length ? "FAIL" : "ok  "} ${route}  LCP ${r.lcpMs}ms  CLS ${r.cls}  ` +
        `long-task ${r.longTaskMs}ms  ${(r.transferBytes / 1024).toFixed(0)}KiB  ${r.requests} req` +
        (breaches.length ? `\n     ${breaches.join("; ")}` : ""),
    );
  }
} finally {
  await browser.close();
}
if (jsonOut) writeFileSync(jsonOut, JSON.stringify({ baseUrl, results }, null, 2));
console.log(
  failed
    ? "\nPerf gate FAILED — see breaches above (budgets: " + budgetsPath + ")."
    : "\nPerf gate passed for " + routes.length + " route(s) at 390px.",
);
process.exit(failed ? 1 : 0);
