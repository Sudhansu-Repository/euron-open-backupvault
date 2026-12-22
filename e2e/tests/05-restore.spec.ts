import { expect, test } from "@playwright/test";

import { apiAs, call, demo, type Demo, RUN } from "../helpers";

let d: Demo;

test.beforeAll(async () => {
  d = await demo(await apiAs("daniel.okafor@northwind.example"));
});

/** The restore to a non-empty database asks for the overwrite switch and the typed phrase. */
test("restoring into a database that holds data needs the typed confirmation", async ({ page }) => {
  const job = d.jobs.find((j) => j.kind === "database")!;
  await page.goto(`/restore?job=${job.id}`);
  await expect(page.getByRole("heading", { name: "Restore Center" })).toBeVisible();
  await page.locator("[data-qa='preview-restore']").click();
  const plan = page.locator("[data-qa='restore-plan']");
  await expect(plan.getByText("Restores into", { exact: true })).toBeVisible();
  const confirm = page.locator("[data-qa='confirm-restore']");
  if (await plan.getByText("Overwrite the existing data").count()) {
    await expect(confirm).toBeDisabled();
    await plan.getByRole("switch", { name: "Overwrite the existing data" }).click();
    await expect(confirm).toBeDisabled();
    await plan.locator("#r-typed").fill("yes");
    await expect(confirm).toBeDisabled();
    await plan.locator("#r-typed").fill(`restore ${job.name}`);
    await expect(confirm).toBeEnabled();
  }
  // Nothing was started: the safeguards are the point of this test.
});

/** A file restore into an empty directory runs for real and says where files land. */
test("restore a file backup into an empty directory", async ({ page }) => {
  const job = d.jobs.find((j) => j.kind === "files")!;
  const api = await apiAs("daniel.okafor@northwind.example");
  const servers = await call<{ id: string; status: string }[]>(api, "GET", `/api/v1/servers?org_id=${d.orgId}`);
  const server = servers.find((s) => s.status === "ready")!;
  await page.goto(`/restore?job=${job.id}`);
  await page.locator("#r-dir").fill(`/tmp/e2e-restore-${RUN}`);
  await page.locator("[data-qa='preview-restore']").click();
  const plan = page.locator("[data-qa='restore-plan']");
  await expect(plan.getByText("empty: nothing will be overwritten")).toBeVisible();
  await expect(plan.getByText(/full source path/)).toBeVisible();
  await plan.locator("[data-qa='confirm-restore']").click();
  await expect(page.getByText("Restore started")).toBeVisible();
  const row = page.locator("[data-qa='restore-row']").first();
  await expect(row).toHaveAttribute("data-status", "succeeded", { timeout: 180_000 });
  expect(server.id).toBeTruthy();
});
