import { expect, test } from "@playwright/test";

import { apiAs, demo, type Demo } from "../helpers";

let d: Demo;

test.beforeAll(async () => {
  d = await demo(await apiAs("daniel.okafor@northwind.example"));
});

test("a job page shows the readiness evidence behind its score", async ({ page }) => {
  const job = d.jobs[0];
  await page.goto(`/jobs/${job.id}`);
  const parts = page.locator("[data-qa='readiness-component']");
  await expect(parts.first()).toBeVisible();
  expect(await parts.count()).toBeGreaterThanOrEqual(4);
});

/** "Test a restore" restores the newest backup into a throwaway target and checks it. */
test("a recovery test runs to a result", async ({ page }) => {
  test.setTimeout(420_000);
  const job = d.jobs.find((j) => j.kind === "files")!;
  await page.goto(`/jobs/${job.id}`);
  const before = await page.locator("[data-qa='test-row']").count();
  await page.locator("[data-qa='run-test']").click();
  await expect(page.getByText("Recovery test started")).toBeVisible();
  await expect.poll(async () => page.locator("[data-qa='test-row']").count(), { timeout: 60_000 }).toBeGreaterThan(before);
  const newest = page.locator("[data-qa='test-row']").first();
  await expect(newest).toHaveAttribute("data-status", /passed|failed|error/, { timeout: 360_000 });
  await expect(newest).toHaveAttribute("data-status", "passed");
});
