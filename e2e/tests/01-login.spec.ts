import { expect, test } from "@playwright/test";

import { ADMIN, PASSWORD, watchConsole } from "../helpers";

test.describe("sign in", () => {
  test("the real form signs the admin into the overview", async ({ browser }) => {
    const context = await browser.newContext();
    const page = await context.newPage();
    const errors = watchConsole(page);

    await page.goto("/login");
    await expect(page.getByRole("heading", { name: "Sign in to BackupVault" })).toBeVisible();
    await page.fill("#email", ADMIN.email);
    await page.fill("#password", PASSWORD);
    await Promise.all([
      page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 15_000 }),
      page.getByRole("button", { name: "Sign in" }).click(),
    ]);
    if (new URL(page.url()).pathname !== "/overview") await page.goto("/overview");
    await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
    expect(errors, errors.join("\n")).toEqual([]);
    await context.close();
  });

  test("a wrong password is refused and stays on the form", async ({ browser }) => {
    const context = await browser.newContext();
    const page = await context.newPage();
    await page.goto("/login");
    await page.fill("#email", ADMIN.email);
    await page.fill("#password", "not-the-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("heading", { name: "Sign in to BackupVault" })).toBeVisible();
    await context.close();
  });
});