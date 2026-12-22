import { expect, test } from "@playwright/test";

import { apiAs, call, demo, watchConsole } from "../helpers";

/** Acceptance B13: the seeded demo shows a protected fleet end to end over the real stack. */
test("the demo organization is a protected fleet with real evidence", async ({ page }) => {
  const errors = watchConsole(page);
  const d = await demo(await apiAs("priya.raman@northwind.example"));
  expect(d.jobs.length).toBeGreaterThanOrEqual(4);
  expect(d.jobs.some((j) => j.kind === "database")).toBe(true);
  expect(d.jobs.some((j) => j.kind === "files")).toBe(true);

  await page.goto("/overview");
  await expect(page.locator("[data-qa='readiness-list'] li").first()).toBeVisible();
  await expect(page.locator("[data-qa='alerts']")).toBeVisible();
  await expect(page.locator("[data-qa='activity'] li").first()).toBeVisible();

  const api = await apiAs("priya.raman@northwind.example");
  const dests = await call<{ status: string }[]>(api, "GET", `/api/v1/destinations?org_id=${d.orgId}`);
  expect(dests.length).toBeGreaterThanOrEqual(3);
  const servers = await call<{ status: string }[]>(api, "GET", `/api/v1/servers?org_id=${d.orgId}`);
  expect(servers.some((s) => s.status === "ready")).toBe(true);
  const runs = await call<{ items: { status: string }[] }>(api, "GET", `/api/v1/runs?org_id=${d.orgId}&limit=100`);
  expect(runs.items.some((r) => r.status === "succeeded")).toBe(true);
  expect(runs.items.some((r) => r.status === "failed")).toBe(true);
  const restores = await call<{ status: string }[]>(api, "GET", `/api/v1/restores?org_id=${d.orgId}`);
  expect(restores.some((r) => r.status === "succeeded")).toBe(true);
  const tests = await call<{ status: string }[]>(api, "GET", `/api/v1/recovery-tests?org_id=${d.orgId}`);
  expect(tests.some((t) => t.status === "passed")).toBe(true);

  for (const path of ["/databases", "/files", "/schedules", "/notifications", "/team", "/settings"]) {
    await page.goto(path);
    await expect(page.locator("main h1, main [role='heading']").first()).toBeVisible();
  }
  expect(errors, errors.join("\n")).toEqual([]);
});
