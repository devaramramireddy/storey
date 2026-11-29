import { expect, type Page } from "@playwright/test";

/** Registers a fresh user in Keycloak and creates a workspace. */
export async function signUpWithWorkspace(page: Page, workspace = "E2E Realty") {
  const email = `e2e-${crypto.randomUUID()}@example.com`;
  const password = `E2e-${crypto.randomUUID()}`;
  await page.goto("/");
  await page.getByRole("button", { name: "Create an account" }).click();
  const field = (name: string) => page.getByRole("textbox", { name, exact: true });
  await field("Email").fill(email);
  await field("Password").fill(password);
  await field("Confirm password").fill(password);
  await field("First name").fill("Eve");
  await field("Last name").fill("Tester");
  await page.getByRole("button", { name: "Register" }).click();
  await expect(page.getByRole("heading", { name: "Create your workspace" })).toBeVisible();
  await page.getByLabel("Workspace name").fill(workspace);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: workspace })).toBeVisible();
  return { email, password };
}
