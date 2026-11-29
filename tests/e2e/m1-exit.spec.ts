import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { signUpWithWorkspace } from "./helpers";

const WORKBOOK = path.resolve(import.meta.dirname, "../../samples/real-estate/data/storey-sample.xlsx");

async function uploadSheet(page: Page, sheet: string) {
  await page.getByRole("link", { name: "Upload data" }).click();
  await page.getByLabel("Choose a file").setInputFiles(WORKBOOK);
  await expect(page.getByRole("heading", { name: "Check your columns" })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel(new RegExp(`^${sheet}`)).check();
  await page.getByLabel("Dataset name").fill(sheet);
  await page.getByRole("button", { name: "Create dataset" }).click();
  await expect(page.getByRole("link", { name: sheet, exact: true })).toBeVisible({ timeout: 60_000 });
}

async function reviewAll(page: Page, dataset: string) {
  await page.getByRole("link", { name: dataset, exact: true }).click();
  await page.getByRole("button", { name: "Mark all as reviewed" }).click();
  await expect(page.getByRole("button", { name: "Mark all as reviewed" })).toBeHidden();
  await page.getByRole("link", { name: "Storey" }).click();
}

async function addMeasure(page: Page, name: string, formula: string) {
  await page.getByRole("button", { name: "New measure in Transactions" }).click();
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

test("M1 exit: spreadsheet to a governed public dashboard", async ({ page, browser }) => {
  test.setTimeout(240_000);
  await signUpWithWorkspace(page);

  // 1. Upload the sample workbook twice: Transactions, then Leads (personal data).
  await uploadSheet(page, "Transactions");
  await uploadSheet(page, "Leads");
  await reviewAll(page, "Leads");

  // 2. Three measures with formulas.
  await page.getByRole("link", { name: "Model" }).click();
  await addMeasure(page, "Total Sales", "SUM([price_aed])");
  await addMeasure(page, "Deals", "COUNT([txn_id])");
  await addMeasure(page, "Average Price", "DIVIDE([Total Sales], [Deals])");

  // 3. A two-page dashboard.
  await page.getByRole("link", { name: "Storey" }).click();
  await page.getByRole("button", { name: "New dashboard" }).click();
  await page.getByLabel("Dashboard name").fill("Dubai market");
  await page.getByRole("button", { name: "Create" }).click();
  const panel = page.locator("aside");
  await page.getByRole("button", { name: "Add KPI" }).click();
  await panel.getByLabel("Title").fill("Total sales");
  await panel.getByLabel("Dataset").selectOption({ label: "Transactions" });
  await panel.getByLabel("Measure").selectOption("Total Sales");
  await page.getByRole("button", { name: "Add bar chart" }).click();
  await panel.getByLabel("Title").fill("Average price by type");
  await panel.getByLabel("Dataset").selectOption({ label: "Transactions" });
  await panel.getByLabel("Measure", { exact: true }).selectOption("Average Price");
  await panel.getByLabel("Group by").selectOption("unit_type");
  await page.getByRole("button", { name: "Add filter" }).click();
  await panel.getByLabel("Title").fill("Unit type");
  await panel.getByLabel("Dataset").selectOption({ label: "Transactions" });
  await panel.getByLabel("Field").selectOption("unit_type");
  await page.getByRole("button", { name: "Add page" }).click();
  await page.getByRole("button", { name: "Add table" }).click();
  await panel.getByLabel("Title").fill("Deals by bedrooms");
  await panel.getByLabel("Dataset").selectOption({ label: "Transactions" });
  await panel.getByLabel("Rows", { exact: true }).selectOption("bedrooms");
  await panel.getByLabel("Measure", { exact: true }).selectOption("Deals");

  // 4. A table of lead emails is blocked by the privacy check, then removed.
  await page.getByRole("button", { name: "Add table" }).click();
  await panel.getByLabel("Title").fill("Lead emails");
  await panel.getByLabel("Dataset").selectOption({ label: "Leads" });
  await panel.getByLabel("Rows", { exact: true }).selectOption("email");
  await saved(page);
  await page.getByRole("button", { name: "Publish" }).click();
  const dialog = page.getByRole("dialog", { name: "Publish dashboard" });
  await dialog.getByRole("button", { name: "Check privacy" }).click();
  await expect(dialog.getByText(/\[email\] holds personal data/)).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Publish now" })).toBeDisabled();
  await dialog.getByRole("button", { name: "Close" }).click();
  await panel.getByRole("button", { name: "Remove widget" }).click();
  await saved(page);

  // 5. Publish publicly.
  await page.getByRole("button", { name: "Publish" }).click();
  await dialog.getByRole("button", { name: "Check privacy" }).click();
  await expect(dialog.getByText(/No privacy issues/)).toBeVisible();
  await dialog.getByRole("button", { name: "Publish now" }).click();
  await expect(dialog.getByText("Live", { exact: true })).toBeVisible({ timeout: 60_000 });
  const link = await dialog.getByLabel("Link", { exact: true }).inputValue();

  // 6. A signed-out visitor: first value in under 2 s; the filter changes it.
  const visitor = await browser.newContext();
  const pub = await visitor.newPage();
  const kpi = pub.getByRole("region", { name: "Total sales" });
  const started = Date.now();
  await pub.goto(link);
  await expect(kpi.getByText(/\d/).first()).toBeVisible({ timeout: 5_000 });
  const elapsed = Date.now() - started;
  expect(elapsed, `first value after ${elapsed} ms`).toBeLessThan(2_000);
  const before = await kpi.innerText();
  const filter = pub.getByRole("combobox", { name: "Unit type" });
  const options = await filter.locator("option").allInnerTexts();
  await filter.selectOption({ label: options[1] ?? "" });
  await expect(kpi).not.toHaveText(before);
  await expect(pub.getByRole("button", { name: "Sign in" })).toHaveCount(0);
  await pub.getByRole("button", { name: "Page 2" }).click();
  await expect(pub.getByRole("region", { name: "Deals by bedrooms" })).toBeVisible();
  await visitor.close();
});
