import { expect, test } from "@playwright/test";

import { RUN } from "../helpers";

test("an admin creates and deletes a retention policy", async ({ page }) => {
  const name = `E2E keep ${RUN}`;
  await page.goto("/retention");
  await expect(page.getByRole("heading", { name: "Retention" })).toBeVisible();
  await expect(page.getByText(/never deletes a protected backup/)).toBeVisible();
  await page.locator("[data-qa='add-policy']").click();
  const dialog = page.getByRole("dialog");
  await dialog.locator("#p-name").fill(name);
  await dialog.getByRole("button", { name: "Create policy" }).click();
  const row = page.locator("[data-qa='policy-row']", { hasText: name });
  await expect(row).toBeVisible();
  await row.getByRole("button").last().click();
  await page.getByRole("dialog").getByRole("button", { name: /^Delete/ }).click();
  await expect(row).toHaveCount(0);
});
