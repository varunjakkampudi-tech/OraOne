import { defineConfig } from "@playwright/test";
import base from "../playwright.config";

/**
 * Real-backend journeys only (see the journey.spec.ts and
 * admin-journey.spec.ts headers for the CI services they need). Kept
 * separate from playwright.config.ts so the default mocked suite never
 * picks them up:
 *
 *   E2E_REAL_BACKEND=1 ... bunx playwright test --config e2e/journey.config.ts
 *
 * One worker: each journey is serial and shares one seeded account.
 */
export default defineConfig({
  ...base,
  // Relative to this config file, unlike the root config's "./e2e".
  testDir: ".",
  testMatch: ["journey.spec.ts", "admin-journey.spec.ts"],
  fullyParallel: false,
  workers: 1,
  timeout: 300_000,
});
