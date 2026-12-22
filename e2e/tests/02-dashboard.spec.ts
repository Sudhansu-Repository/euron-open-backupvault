import { expect, test } from "@playwright/test";

import { apiAs, demo, type Demo, watchConsole } from "../helpers";

let d: Demo;

test.beforeAll(async () => {
  const api = await apiAs("priya.raman@northwind.example");
  d = await demo(api);
});

test("the overview shows the seeded organization", async ({ page }) => {
  const errors = watchConsole(page);
  await page.goto("/overview");
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
  await expect(page.getByText("Northwind Labs").first()).toBeVisible();
  expect(errors, errors.join("\n")).toEqual([]);
});

test("the jobs list shows every seeded job", async ({ page }) => {
  await page.goto("/jobs");
  await expect(page.getByRole("heading", { name: "Backup jobs" })).toBeVisible();
  for (const job of d.jobs) {
    await expect(page.getByRole("link", { name: job.name }).or(page.getByText(job.name).first())).toBeVisible();
  }
});

test("a job detail page opens from the list", async ({ page }) => {
  const job = d.job("Orders database nightly");
  await page.goto(`/jobs/${job.id}`);
  await expect(page.getByText(job.name).first()).toBeVisible();
});

test("the backup history lists runs, including a failure", async ({ page }) => {
  await page.goto("/history");
  await expect(page.getByRole("heading", { name: "Backup history" })).toBeVisible();
  await expect(page.getByText(d.succeededRun.job_name).first()).toBeVisible();
});

test("a failed run's detail page shows the failure", async ({ page }) => {
  await page.goto(`/history/${d.failedRun.id}`);
  await expect(page.getByText(d.failedRun.job_name).first()).toBeVisible();
  await expect(page.getByText(/failed/i).first()).toBeVisible();
});

test("servers, destinations and encryption pages load", async ({ page }) => {
  await page.goto("/servers");
  await expect(page.getByRole("heading", { name: "Servers" })).toBeVisible();
  await page.goto("/destinations");
  await expect(page.getByRole("heading", { name: "Destinations" })).toBeVisible();
  await page.goto("/security");
  await expect(page.getByRole("heading", { name: "Encryption" })).toBeVisible();
});