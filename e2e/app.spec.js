// End-to-end: the real web app in a real browser against the throw-away e2e backend (fake models).
import { expect, test } from "@playwright/test";

test.describe.configure({ mode: "serial" });

const EMAIL = `e2e-${Date.now()}@test.in`;
const PASS = "e2e-pass-123";
const NEW_PASS = "e2e-pass-456";
const PDF = { name: "form16.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 e2e fake form 16") };
const main = (page) => page.getByRole("main");

async function login(page, email, password) {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.locator('input[type="password"]').fill(password);
  await page.getByRole("button", { name: "Log in", exact: true }).click();
}

test("register, upload, check, compare with explanation, export", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Create an account" }).click();
  await page.getByLabel("Email").fill(EMAIL);
  await page.locator('input[type="password"]').fill(PASS);
  await page.getByRole("checkbox").first().check();                      // privacy notice (required)
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(main(page).getByRole("heading", { name: "Documents" })).toBeVisible();
  await page.locator('input[type="file"]').setInputFiles(PDF);
  const next = main(page).getByRole("button", { name: "Continue to overview" });
  await expect(next).toBeEnabled({ timeout: 30_000 });                   // read by the (fake) models
  await next.click();
  await main(page).getByRole("button", { name: "Check numbers and compare" }).click();
  await main(page).getByRole("button", { name: "Compare regimes" }).first().click();

  await expect(main(page).getByRole("heading", { name: /new regime saves you/i })).toBeVisible();
  const why = main(page).getByRole("heading", { name: "Why this result?" });
  await expect(why).toBeVisible();
  await expect(main(page).getByText(/so the new regime saves you ₹1,59,900/)).toBeVisible();

  for (const name of ["Excel", "CSV"]) {                                  // the export downloads work
    const href = await main(page).getByRole("link", { name, exact: true }).first().getAttribute("href");
    const res = await page.request.get(href);
    expect(res.status()).toBe(200);
    expect(res.headers()["content-disposition"]).toContain("TaxSync_values_");
  }

  await page.getByRole("button", { name: "Language" }).click();          // Hindi
  await expect(main(page).getByRole("heading", { name: "यह नतीजा क्यों?" })).toBeVisible();
  await page.getByRole("button", { name: "Language" }).click();          // back to English
});

test("help page: steps, glossary search, questions", async ({ page }) => {
  await login(page, EMAIL, PASS);
  await page.getByRole("button", { name: "Help", exact: true }).first().click();
  await expect(main(page).getByRole("heading", { name: "Help and user manual" })).toBeVisible();
  await expect(main(page).getByText("Upload your documents")).toBeVisible();
  await main(page).getByPlaceholder(/Search help/).fill("80C");
  await expect(main(page).getByText("Section 80C", { exact: true })).toBeVisible();
  await expect(main(page).getByText("Permanent Account Number", { exact: false })).toHaveCount(0);
});

test("a reset link opens the reset form even while logged in", async ({ page }) => {
  await login(page, EMAIL, PASS);
  await expect(main(page)).toBeVisible();
  await page.goto("/?reset=not-a-real-token");
  await expect(page.getByRole("heading", { name: "Choose a new password" })).toBeVisible();
});

test("change password logs out other devices, then log in with the new one", async ({ page, browser }) => {
  const other = await browser.newContext();                               // a second device
  const phone = await other.newPage();
  await login(phone, EMAIL, PASS);
  await expect(main(phone)).toBeVisible();

  await login(page, EMAIL, PASS);
  await page.getByRole("button", { name: "Settings" }).first().click();
  await main(page).getByLabel("Current password").fill(PASS);
  await main(page).getByLabel("New password", { exact: true }).fill(NEW_PASS);
  await main(page).getByLabel("New password again").fill(NEW_PASS);
  await main(page).getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Password changed. Other devices were logged out.")).toBeVisible();

  const r = await phone.request.get("/api/auth/me");                      // the other device is out
  expect(r.status()).toBe(401);
  await other.close();

  await page.getByRole("button", { name: "Log out" }).first().click();
  await login(page, EMAIL, NEW_PASS);
  await expect(main(page)).toBeVisible();
});

test("admin deletes the test account on the Users page", async ({ page }) => {
  await login(page, "admin@e2e.test", "e2e-admin-pass");
  await page.getByRole("button", { name: "Users", exact: true }).click();
  await expect(main(page).getByRole("heading", { name: "Users" })).toBeVisible();
  await main(page).getByPlaceholder("Search by email").fill(EMAIL);
  await main(page).getByRole("checkbox", { name: EMAIL }).check();
  await main(page).getByRole("button", { name: "Delete 1 selected" }).click();
  await main(page).getByRole("button", { name: "Yes, delete" }).click();
  await expect(main(page).getByText("1 account(s) deleted").first()).toBeVisible();
  await expect(main(page).getByText("No accounts match.")).toBeVisible();
  await expect(main(page).getByRole("checkbox", { name: "admin@e2e.test" })).toHaveCount(0); // filtered out by search
});

test("installable: manifest and service worker are served; no sideways scrolling on a phone", async ({ page }) => {
  const m = await page.request.get("/manifest.json");
  expect(m.status()).toBe(200);
  expect((await m.json()).name).toBe("TaxSync AI");
  expect((await page.request.get("/sw.js")).status()).toBe(200);
  await login(page, "admin@e2e.test", "e2e-admin-pass");
  for (const width of [360, 390]) {                                       // small Android, iPhone
    await page.setViewportSize({ width, height: 800 });
    for (const name of ["Help", "Settings"]) {
      await page.getByRole("button", { name, exact: true }).first().click();
      await expect(main(page).getByRole("heading").first()).toBeVisible();
      const wide = await page.evaluate(() => document.documentElement.scrollWidth);
      expect(wide, `${name} at ${width}px`).toBeLessThanOrEqual(width);
    }
  }
});
