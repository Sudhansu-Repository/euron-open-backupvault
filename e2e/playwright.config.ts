import { defineConfig, devices } from "@playwright/test";

process.env.E2E_RUN ||= Date.now().toString(36).slice(-5);

/**
 * Browser end-to-end tests against the running local stack (`make up && make demo`): the
 * dashboard, the API, the agent gateway, the worker, the demo server's agent and the demo
 * source and target databases.
 *
 *   pnpm test                 every suite
 *   E2E_HEADED=1 pnpm test    watch it
 *
 * Backups, restores and recovery tests are real: each one runs on the demo server's agent
 * against real databases and files. The suites share one stack, so they run in a single
 * worker, in file order.
 */
export default defineConfig({
  testDir: "./tests",
  globalSetup: "./global-setup.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 300_000,
  expect: { timeout: 30_000 },
  reporter: [["list"], ["html", { outputFolder: "playwright-report", open: "never" }]],
  outputDir: "test-results",
  use: {
    baseURL: process.env.WEB_URL || "http://localhost:6310",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    headless: !process.env.E2E_HEADED,
    storageState: ".auth/admin.json",
    viewport: { width: 1440, height: 900 },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
});
