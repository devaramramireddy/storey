import path from "node:path";

import { expect, test } from "@playwright/test";

import { signUpWithWorkspace } from "./helpers";

const SAMPLES = path.resolve(import.meta.dirname, "../../samples/real-estate/data");

test("upload a CSV, confirm the schema and see the dataset", async ({ page }) => {
  await signUpWithWorkspace(page);
  await expect(
    page.getByText("No data yet. Upload a CSV, Excel or Parquet file to get started."),
  ).toBeVisible();

  await page.getByRole("link", { name: "Upload data" }).click();
  await page.getByLabel("Choose a file").setInputFiles(path.join(SAMPLES, "transactions.csv"));

  await expect(page.getByRole("heading", { name: "Check your columns" })).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByLabel("Type for price_aed")).toHaveValue("integer");
  await expect(page.getByLabel("Type for txn_date")).toHaveValue("date");
  await page.getByRole("button", { name: "Create dataset" }).click();

  await expect(page.getByText("transactions", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("20,000 rows")).toBeVisible();
});

test("upload an Excel workbook with several tables and pick one", async ({ page }) => {
  await signUpWithWorkspace(page);
  await page.getByRole("link", { name: "Upload data" }).click();
  await page
    .getByLabel("Choose a file")
    .setInputFiles(path.join(SAMPLES, "storey-edge-cases.xlsx"));
  await expect(page.getByRole("heading", { name: "Check your columns" })).toBeVisible({
    timeout: 30_000,
  });
  await page.getByLabel(/Sales report \(table 2\)/).check();
  await expect(page.getByLabel("Column name for Agent")).toBeVisible();
  await page.getByLabel("Dataset name").fill("Agents");
  await page.getByRole("button", { name: "Create dataset" }).click();
  await expect(page.getByText("Agents", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("8 rows")).toBeVisible();
});
