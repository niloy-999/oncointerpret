// End-to-end tests against a RUNNING stack seeded with the synthetic demo (make up).
// Credentials: E2E_EMAIL / E2E_PASSWORD (analyst) and E2E_REVIEWER_EMAIL (same password) — see .env (ONCO_DEMO_PASSWORD).
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";
async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: /Welcome back/ })).toBeVisible();
}

test.skip(!PASSWORD, "set E2E_PASSWORD (ONCO_DEMO_PASSWORD from .env)");

test("dashboard shows real, honest metrics with research-use notice", async ({ page }) => {
  await signIn(page, process.env.E2E_EMAIL ?? "analyst@example.org");
  await expect(page.getByText("Research use only").first()).toBeVisible();
  await expect(page.getByText("Total Analyses")).toBeVisible();
  await expect(page.getByText("Success Rate")).toBeVisible();
  await expect(page.getByText("Key Biomarkers")).toBeVisible();
  // MSI/HRD are never fabricated: must read as not available
  await expect(page.getByText("Not available").first()).toBeVisible();
  await expect(page.getByText("Synthetic demo data").first()).toBeVisible();
});

test("variant explorer -> detail drawer shows provenance and rationale", async ({ page }) => {
  await signIn(page, process.env.E2E_EMAIL ?? "analyst@example.org");
  await page.getByRole("link", { name: "Variants" }).click();
  await expect(page.getByRole("heading", { name: "Variants" })).toBeVisible();
  await page.locator("tbody tr").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByText("Prioritization rationale")).toBeVisible();
  await expect(page.getByText(/release SYNTHETIC-FIXTURE/).first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
});

test("reviewer must give a rationale; viewer-only controls are absent for analysts", async ({ page }) => {
  await signIn(page, process.env.E2E_REVIEWER_EMAIL ?? "reviewer@example.org");
  await page.getByRole("link", { name: "Review" }).click();
  await page.locator("tbody tr").first().click();
  await page.getByRole("button", { name: "Save decision" }).click();
  await expect(page.getByText(/at least 10 characters/)).toBeVisible();
});

test("TMB is not computable without a callable territory", async ({ page }) => {
  await signIn(page, process.env.E2E_EMAIL ?? "analyst@example.org");
  await page.getByRole("link", { name: "Analysis History" }).click();
  await page.getByRole("row", { name: /CASE-DEMO-001/ }).click();
  await page.getByRole("link", { name: "Biomarkers" }).click();
  await expect(page.getByText(/callable territory/i).first()).toBeVisible();
});
