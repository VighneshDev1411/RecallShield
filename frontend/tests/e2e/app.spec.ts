import { expect, test } from "@playwright/test";
import { officialImagePath, signIn } from "./helpers";

test("text search returns real candidates with official links and evidence", async ({ page }) => {
  await page.goto("/search?mode=describe&q=small%20black%20portable%20charger");
  await expect(page.getByRole("heading", { name: "Candidate recall notices" })).toBeVisible({ timeout: 45_000 });
  const firstCard = page.locator("article").first();
  await expect(firstCard.getByRole("link", { name: "Review official notice" })).toHaveAttribute("href", /cpsc\.gov/);
  await expect(page.getByRole("heading", { name: "Retrieval trace" })).toBeVisible();
  await expect(page.getByText("%")).toHaveCount(0);
});

test("identifier refinement keeps context and shows model evidence for A1263", async ({ page }) => {
  await page.goto("/search?mode=describe&q=small%20black%20portable%20charger");
  await expect(page.getByRole("heading", { name: "Candidate recall notices" })).toBeVisible({ timeout: 45_000 });
  await page.getByRole("button", { name: /Add model, serial/ }).click();
  await page.locator('input[name="model"]').fill("A1263");
  await page.getByRole("button", { name: "Search recalls" }).click();
  const card = page.locator("article", { hasText: "Anker PowerCore 10000" }).first();
  await expect(card).toBeVisible({ timeout: 30_000 });
  await expect(card.getByText("Potential match — verify against official notice")).toBeVisible();
  await card.getByRole("button", { name: "Why this matched" }).click();
  await expect(card.getByText("strict match")).toBeVisible();
  await expect(card.getByRole("rowheader", { name: "Manufacturer serial check" })).toBeVisible();
  await expect(page.locator("#query-text")).toHaveValue("small black portable charger");
});

test("photo search uses an uploaded official-style image", async ({ page }) => {
  await page.goto("/search?mode=photo");
  await page.locator("#photo-input").setInputFiles(officialImagePath());
  await page.getByRole("button", { name: "Search recalls" }).click();
  await expect(page.getByRole("heading", { name: "Candidate recall notices" })).toBeVisible({ timeout: 45_000 });
  await expect(page.getByText("planner branch")).toContainText("photo only");
});

test("malicious upload is rejected with a clear error, not empty results", async ({ page }) => {
  await page.goto("/search?mode=photo");
  await page.locator("#photo-input").setInputFiles({ name: "evil.png", mimeType: "image/png", buffer: Buffer.from("<script>alert(1)</script>") });
  await page.getByRole("button", { name: "Search recalls" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Only JPEG, PNG and WebP" })).toBeVisible();
});

test("recall detail shows official source and rule provenance", async ({ page }) => {
  await page.goto("/search?mode=identifier&model=A1263");
  const link = page.getByRole("link", { name: "Notice details" }).first();
  await expect(link).toBeVisible({ timeout: 45_000 });
  await link.click();
  await expect(page.getByRole("link", { name: "Open the official CPSC notice" })).toHaveAttribute("href", /cpsc\.gov/);
  await expect(page.getByText("Applicability rules")).toBeVisible();
});

test("keyboard users can reach search mode tabs and submit", async ({ page }) => {
  await page.goto("/search");
  await page.keyboard.press("Tab");
  await expect(page.getByText("Skip to content")).toBeFocused();
  await page.getByRole("tab", { name: "Describe it" }).focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("tab", { name: "Photo" })).toBeFocused();
});

test("sign-in, inventory lifecycle, opt-in toggle and alerts", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Your inventory" })).toBeVisible();
  await page.getByRole("button", { name: "Add item" }).click();
  const name = `E2E test kettle ${Date.now()}`;
  await page.getByLabel("Name (required)").fill(name);
  await page.getByLabel("Model number").fill("E2E-0001");
  await page.getByRole("button", { name: "Add item" }).last().click();
  const card = page.locator("li", { hasText: name });
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Description").fill("Edited by end-to-end test");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(card.getByText("revision 2")).toBeVisible();
  await card.getByRole("switch").click();
  await expect(card.getByRole("switch")).toHaveText("Alerts: on");
  await card.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(card).toHaveCount(0);
  await page.goto("/notifications");
  await expect(page.getByRole("heading", { name: "Recall alerts" })).toBeVisible();
  const alert = page.locator("li").filter({ hasText: "Anker PowerCore 10000" }).first();
  await expect(alert).toBeVisible();
  const toggle = alert.getByRole("button", { name: /Mark as/ });
  const before = await toggle.textContent();
  await toggle.click();
  await expect(alert.getByRole("button", { name: /Mark as/ })).not.toHaveText(before ?? "");
});

test("cross-user inventory ids are not accessible", async ({ page, request }) => {
  await signIn(page);
  const response = await page.request.get("/api/v1/inventory/00000000-0000-0000-0000-000000000000");
  expect(response.status()).toBe(404);
  const anonymous = await request.get("/api/v1/inventory");
  expect(anonymous.status()).toBe(401);
});

test("research dashboard renders measured runs or an explicit empty state", async ({ page }) => {
  await page.goto("/research");
  const empty = page.getByText("No benchmark run imported yet.");
  const selector = page.getByLabel("Run");
  await expect(empty.or(selector)).toBeVisible({ timeout: 20_000 });
});
