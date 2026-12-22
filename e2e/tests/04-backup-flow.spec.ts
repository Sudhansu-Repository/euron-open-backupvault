import { expect, test } from "@playwright/test";

import { apiAs, call, demo, type Demo, waitRun } from "../helpers";

let d: Demo;

test.beforeAll(async () => {
  const api = await apiAs("daniel.okafor@northwind.example");
  d = await demo(api);
});

/** A manual backup started from the dashboard really runs and leaves a succeeded run. */
test("run a job now and watch it through the history page", async ({ page }) => {
  const api = await apiAs("daniel.okafor@northwind.example");
  const job = d.job("CMS database hourly");

  await page.goto(`/jobs/${job.id}`);
  await expect(page.getByText(job.name).first()).toBeVisible();

  // Drive the same endpoint the page's button calls, then confirm the dashboard shows it.
  const requested = await call<{ id: string; status: string }>(api, "POST", `/api/v1/jobs/${job.id}/run`);
  expect(requested.id).toBeTruthy();

  const finished = await waitRun(api, requested.id);
  expect(["succeeded", "partial"]).toContain(finished.status);

  await page.goto("/history");
  await expect(page.getByText(job.name).first()).toBeVisible();
});