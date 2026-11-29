import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { signUpWithWorkspace } from "./helpers";

const SAMPLES = path.resolve(import.meta.dirname, "../../samples/real-estate/data");

async function addMeasure(page: Page, name: string, formula: string, preview: RegExp) {
  await page.getByRole("button", { name: "New measure in transactions" }).click();
  const form = page.getByRole("form", { name: "New measure" });
  await form.getByLabel("Name").fill(name);
  await form.getByRole("combobox", { name: "Formula" }).fill(formula);
  await form.getByRole("combobox", { name: "Formula" }).press("Escape");
  await expect(form.getByRole("table", { name: "Preview" })).toContainText(preview);
  await form.getByRole("button", { name: "Save measure" }).click();
  await expect(page.getByText(formula, { exact: true })).toBeVisible();
}

test("define three measures with formulas and see their values", async ({ page }) => {
  await signUpWithWorkspace(page);
  await page.getByRole("link", { name: "Upload data" }).click();
  await page.getByLabel("Choose a file").setInputFiles(path.join(SAMPLES, "transactions.csv"));
  await page.getByRole("button", { name: "Create dataset" }).click({ timeout: 30_000 });
  await expect(page.getByText("20,000 rows")).toBeVisible({ timeout: 30_000 });

  await page.getByRole("link", { name: "Model" }).click();
  await expect(page.getByRole("heading", { name: "transactions" })).toBeVisible();

  await addMeasure(page, "Total Sales", "SUM([price_aed])", /\d{1,3}(,\d{3}){3,}/);
  await addMeasure(page, "Deals", "COUNT([txn_id])", /20,000/);
  await addMeasure(page, "Avg Price", "DIVIDE([Total Sales], [Deals])", /\d{1,3}(,\d{3})+/);

  // A row-level formula is rejected as a measure with a plain explanation.
  await page.getByRole("button", { name: "New measure in transactions" }).click();
  const form = page.getByRole("form", { name: "New measure" });
  await form.getByRole("combobox", { name: "Formula" }).fill("[price_aed] * 2");
  await expect(form.getByText(/works row by row/)).toBeVisible();
});
