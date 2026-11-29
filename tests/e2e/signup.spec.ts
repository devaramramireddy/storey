import { expect, test } from "@playwright/test";

import { signUpWithWorkspace } from "./helpers";

test("a new user signs up, creates a workspace and sees the empty home", async ({ page }) => {
  const email = `e2e-${crypto.randomUUID()}@example.com`;
  const password = `E2e-${crypto.randomUUID()}`;

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Storey" })).toBeVisible();
  await page.getByRole("button", { name: "Create an account" }).click();

  // Keycloak registration page
  const field = (name: string) => page.getByRole("textbox", { name, exact: true });
  await field("Email").fill(email);
  await field("Password").fill(password);
  await field("Confirm password").fill(password);
  await field("First name").fill("Eve");
  await field("Last name").fill("Tester");
  await page.getByRole("button", { name: "Register" }).click();

  // Back in Storey: no workspaces yet
  await expect(page.getByRole("heading", { name: "Create your workspace" })).toBeVisible();
  await page.getByLabel("Workspace name").fill("E2E Realty");
  await page.getByRole("button", { name: "Create workspace" }).click();

  await expect(page.getByRole("heading", { name: "E2E Realty" })).toBeVisible();
  await expect(page.getByText("No dashboards yet")).toBeVisible();
  await expect(page.getByText(email)).toBeVisible();
});

test("signed-out visitors never see workspace content", async ({ page }) => {
  await page.goto("/w/01900000-0000-7000-8000-000000000000");
  // Cross-user isolation is covered by the API tests (AUTH-2).
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});

test("reloading keeps you signed in on the same page", async ({ page }) => {
  await signUpWithWorkspace(page);
  await page.getByRole("button", { name: "New dashboard" }).click();
  await page.getByLabel("Dashboard name").fill("Deep link");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("button", { name: "Add text" })).toBeVisible();
  const url = page.url();
  await page.reload();
  await expect(page).toHaveURL(url);
  await expect(page.getByRole("button", { name: "Sign in" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add text" })).toBeVisible();
});
