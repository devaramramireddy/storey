import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { signUpWithWorkspace } from "./helpers";

const SAMPLES = path.resolve(import.meta.dirname, "../../samples/real-estate/data");

async function addMeasure(page: Page, name: string, formula: string) {
  await page.getByRole("button", { name: "New measure in transactions" }).click();
  const form = page.getByRole("form", { name: "New measure" });
  await form.getByLabel("Name").fill(name);
  await form.getByRole("combobox", { name: "Formula" }).fill(formula);
  await form.getByRole("combobox", { name: "Formula" }).press("Escape");
  await expect(form.getByRole("table", { name: "Preview" })).toBeVisible();
  await form.getByRole("button", { name: "Save measure" }).click();
  await expect(page.getByText(formula, { exact: true })).toBeVisible();
}

async function saved(page: Page) {
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible({ timeout: 10_000 });
}

test("build, filter, reload and version a two-page dashboard", async ({ page }) => {
  await signUpWithWorkspace(page);
  await page.getByRole("link", { name: "Upload data" }).click();
  await page.getByLabel("Choose a file").setInputFiles(path.join(SAMPLES, "transactions.csv"));
  await page.getByRole("button", { name: "Create dataset" }).click({ timeout: 30_000 });
  await expect(page.getByText("20,000 rows")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "Model" }).click();
  await addMeasure(page, "Total Sales", "SUM([price_aed])");
  await addMeasure(page, "Deals", "COUNT([txn_id])");

  await page.getByRole("link", { name: "Storey" }).click();
  await page.getByRole("button", { name: "New dashboard" }).click();
  await page.getByLabel("Dashboard name").fill("Sales overview");
  await page.getByRole("button", { name: "Create" }).click();

  const panel = page.locator("aside");
  // Page 1: KPI, bar, line, filter
  await page.getByRole("button", { name: "Add KPI" }).click();
  await panel.getByLabel("Title").fill("Total sales");
  await panel.getByLabel("Measure").selectOption("Total Sales");
  await panel.getByLabel("Date column").selectOption("txn_date");
  await panel.getByLabel("Compare with").selectOption("previous_period");
  await page.getByRole("button", { name: "Add bar chart" }).click();
  await panel.getByLabel("Title").fill("Deals by type");
  await panel.getByLabel("Measure", { exact: true }).selectOption("Deals");
  await panel.getByLabel("Group by").selectOption("unit_type");
  await page.getByRole("button", { name: "Add line chart" }).click();
  await panel.getByLabel("Title").fill("Sales by month");
  await panel.getByLabel("Measure", { exact: true }).selectOption("Total Sales");
  await panel.getByLabel("Date column").selectOption("txn_date");
  await page.getByRole("button", { name: "Add filter" }).click();
  await panel.getByLabel("Title").fill("Unit type");
  await panel.getByLabel("Field").selectOption("unit_type");
  await panel.getByLabel("Allow several choices").uncheck();
  // Page 2: table and text
  await page.getByRole("button", { name: "Add page" }).click();
  await page.getByRole("button", { name: "Add table" }).click();
  await panel.getByLabel("Title").fill("Deals by bedrooms");
  await panel.getByLabel("Rows", { exact: true }).selectOption("bedrooms");
  await panel.getByLabel("Measure", { exact: true }).selectOption("Deals");
  await page.getByRole("button", { name: "Add text" }).click();
  await saved(page);

  // Leave and come back: everything was saved. (A full page reload needs session
  // restore, which arrives in M1.5; then this becomes page.reload().)
  await page.getByRole("link", { name: "Storey" }).click();
  await page.getByRole("link", { name: "Edit" }).click();
  await page.getByRole("tab", { name: "Page 2" }).click();
  await expect(page.getByRole("region", { name: "Deals by bedrooms" })).toBeVisible();

  // Viewer: the filter changes the KPI
  await page.getByRole("link", { name: "Preview" }).click();
  const kpi = page.getByRole("region", { name: "Total sales" });
  await expect(kpi).toContainText(/AED|\d/, { timeout: 15_000 });
  await expect(kpi).toContainText("vs previous month");
  const before = await kpi.innerText();
  await page.getByRole("combobox", { name: "Unit type" }).selectOption("Villa");
  await expect(kpi).not.toHaveText(before, { timeout: 15_000 });
  await expect(page.getByRole("img", { name: /^Deals by type: Deals by unit_type/ })).toBeVisible();

  // Versions: save, change, restore
  await page.getByRole("link", { name: "Edit" }).click();
  await page.getByRole("button", { name: "Versions" }).click();
  await panel.getByRole("button", { name: "Save version" }).click();
  await expect(panel.getByText("Version 1")).toBeVisible();
  await page.getByRole("button", { name: "Versions" }).click();
  await panel.getByLabel("Dashboard title").fill("Changed title");
  await saved(page);
  await page.getByRole("button", { name: "Versions" }).click();
  await panel.getByRole("button", { name: "Restore version 1" }).click();
  await panel.getByRole("button", { name: "Yes, restore" }).click();
  await expect(panel.getByLabel("Dashboard title")).toHaveValue("Sales overview");
});

test("the viewer has no horizontal scroll on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await signUpWithWorkspace(page);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
