import { expect, test } from "@playwright/test";

import { apiAs, call, demo, OPERATOR_EMAIL, signedInContext, VIEWER_EMAIL } from "../helpers";

test("a viewer sees the data but is offered no way to change it", async ({ browser }) => {
  const { context, page } = await signedInContext(browser, VIEWER_EMAIL);
  await page.goto("/jobs");
  await expect(page.getByRole("heading", { name: "Backup jobs" })).toBeVisible();
  await expect(page.getByText("Operators and admins create and run backup jobs.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Create a job" })).toHaveCount(0);
  await page.goto("/retention");
  await expect(page.getByText("Admins manage retention policies.")).toBeVisible();
  await expect(page.locator("[data-qa='add-policy']")).toHaveCount(0);
  await context.close();
});

test("an operator runs backups but does not manage keys or destinations", async ({ browser }) => {
  const { context, page } = await signedInContext(browser, OPERATOR_EMAIL);
  await page.goto("/jobs");
  await expect(page.getByRole("button", { name: "Create a job" }).first()).toBeVisible();
  await page.goto("/security");
  await expect(page.locator("[data-qa='add-key']")).toHaveCount(0);
  await page.goto("/destinations");
  await expect(page.locator("[data-qa='add-destination']")).toHaveCount(0);
  await context.close();
});

test("the API refuses a viewer's mutations and an operator's key management", async () => {
  const d = await demo(await apiAs(OPERATOR_EMAIL));
  const viewer = await apiAs(VIEWER_EMAIL);
  const job = d.jobs[0];
  await call(viewer, "POST", `/api/v1/jobs/${job.id}/run`, undefined, 403);
  await call(viewer, "DELETE", `/api/v1/jobs/${job.id}`, undefined, 403);
  const operator = await apiAs(OPERATOR_EMAIL);
  await call(operator, "POST", "/api/v1/keys", { org_id: d.orgId, name: "nope" }, 403);
});

test("the audit log records who did what, and filters by area", async ({ page }) => {
  await page.goto("/audit");
  await expect(page.getByRole("heading", { name: "Audit log" }).first()).toBeVisible();
  const rows = page.locator("[data-qa='audit-row']");
  await expect(rows.first()).toBeVisible();
  await expect(rows.filter({ hasText: "run." }).first()).toBeVisible();
  await expect(rows.filter({ hasText: OPERATOR_EMAIL }).first()).toBeVisible();
});
