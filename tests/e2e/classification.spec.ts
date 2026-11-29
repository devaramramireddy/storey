import path from "node:path";

import { expect, test } from "@playwright/test";

import { signUpWithWorkspace } from "./helpers";

const SAMPLES = path.resolve(import.meta.dirname, "../../samples/real-estate/data");

test("personal data is flagged on upload and reviewed on the dataset page", async ({ page }) => {
  await signUpWithWorkspace(page);
  await page.getByRole("link", { name: "Upload data" }).click();
  await page.getByLabel("Choose a file").setInputFiles(path.join(SAMPLES, "leads.csv"));
  await expect(page.getByText("Personal data: email")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Create dataset" }).click();

  const link = page.getByRole("link", { name: "leads", exact: true });
  await expect(link).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/columns? to review/)).toBeVisible();
  await link.click();

  await expect(page.getByLabel("Sensitivity for email")).toHaveValue("confidential");
  await page.getByLabel("Sensitivity for lead_id").selectOption("public");
  const dialog = page.getByRole("dialog", { name: "Why is this column less sensitive?" });
  await dialog.getByLabel("Reason").fill("Lead numbers are random and reveal nothing");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByLabel("Sensitivity for lead_id")).toHaveValue("public");

  await page.getByRole("button", { name: "Mark all as reviewed" }).click();
  await expect(page.getByText(/We found personal data/)).toBeHidden();
});
