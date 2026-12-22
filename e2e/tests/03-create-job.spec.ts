import { expect, test } from "@playwright/test";

import { apiAs, call, demo, type Demo, RUN } from "../helpers";

let d: Demo;

test.beforeAll(async () => {
  d = await demo(await apiAs("daniel.okafor@northwind.example"));
});

/** An operator creates a job through the dialog; it appears in the list and can be removed. */
test("create a backup job from the dashboard", async ({ page }) => {
  const name = `E2E job ${RUN}`;
  await page.goto("/jobs");
  await page.getByRole("button", { name: "Create a job" }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Create a backup job" })).toBeVisible();
  await dialog.locator("#j-name").fill(name);
  await dialog.getByRole("button", { name: "Create job" }).click();
  await expect(page.getByText(`${name} created`)).toBeVisible();

  await page.goto("/jobs");
  const row = page.locator("[data-qa='job-row']", { hasText: name });
  await expect(row).toBeVisible();

  // A new job has no backups, so it deletes plainly. Clean up through the API.
  const api = await apiAs("daniel.okafor@northwind.example");
  const jobs = await call<{ id: string; name: string }[]>(api, "GET", `/api/v1/jobs?org_id=${d.orgId}`);
  const created = jobs.find((j) => j.name === name)!;
  await call(api, "DELETE", `/api/v1/jobs/${created.id}`, undefined, 204);
});

test("a job that has no source yet explains what is missing", async ({ page }) => {
  await page.goto("/jobs");
  await page.getByRole("button", { name: "Create a job" }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Store copies at")).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Create job" })).toBeDisabled();
});
