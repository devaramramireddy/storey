import { expect, test, type Page } from "@playwright/test";

import { signUpWithWorkspace } from "./helpers";

async function newDashboard(page: Page, widgets = 2) {
  await page.getByRole("button", { name: "New dashboard" }).click();
  await page.getByLabel("Dashboard name").fill("Layout");
  await page.getByRole("button", { name: "Create" }).click();
  for (let i = 0; i < widgets; i++) await page.getByRole("button", { name: "Add text" }).click();
}

async function saved(page: Page) {
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible({ timeout: 10_000 });
}

test("dragging the resize handle on desktop changes and keeps the widget size", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await signUpWithWorkspace(page);
  await newDashboard(page, 1);
  const width = page.locator("aside").getByLabel("Width (columns)");
  await expect(width).toHaveValue("4");
  const handle = page.locator('[data-testid="dashboard"] .react-resizable-handle').first();
  await handle.waitFor();
  const box = await handle.boundingBox();
  if (!box) throw new Error("no resize handle");
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + 250, box.y + box.height / 2, { steps: 10 });
  await page.mouse.up();
  await expect(width).not.toHaveValue("4");
  const resized = await width.inputValue();
  await saved(page);
  await page.getByRole("link", { name: "Storey" }).click();
  await page.getByRole("link", { name: "Edit" }).click();
  await page.getByRole("button", { name: /^Edit widget/ }).first().click();
  await expect(page.locator("aside").getByLabel("Width (columns)")).toHaveValue(resized);
});

test("the viewer on a phone stacks widgets with no horizontal scroll", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await signUpWithWorkspace(page);
  await newDashboard(page);
  await saved(page);
  await page.setViewportSize({ width: 375, height: 800 });
  // In-app navigation (a direct load needs session restore, M1.5 Task 5).
  await page.getByRole("link", { name: "Storey" }).click();
  await page.getByRole("link", { name: "Layout", exact: true }).click();
  const cards = page.getByTestId("dashboard").getByRole("region");
  await expect(cards).toHaveCount(2);
  const boxes = await Promise.all([cards.nth(0).boundingBox(), cards.nth(1).boundingBox()]);
  expect(boxes[0]?.x).toBe(boxes[1]?.x); // one column
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth))
    .toBeLessThanOrEqual(0);
});
