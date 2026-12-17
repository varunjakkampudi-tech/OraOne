import { defineConfig } from "@playwright/test";
import base from "../playwright.config";

/**
 * Real-backend journey only (see journey.spec.ts header for the CI services
 * it needs). Kept separate from playwright.config.ts so the default mocked
 * suite never picks it up:
 *
 *   E2E_REAL_BACKEND=1 ... bunx playwright test --config e2e/journey.config.ts
 *
 * One worker: the journey is serial and shares one seeded account.
 */
export default defineConfig({
  ...base,
  // Relative to this config file, unlike the root config's "./e2e".
  testDir: ".",
  testMatch: ["journey.spec.ts"],
  fullyParallel: false,
  workers: 1,
  timeout: 300_000,
});
