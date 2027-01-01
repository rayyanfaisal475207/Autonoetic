import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { TERMS, TERMS_PARAGRAPHS, TERMS_PATH } from "./terms";

/** Browser-side API mock: no backend needed. `signedIn` decides what /me answers. */
async function mockApi(page: Page, state: { signedIn: boolean }) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const json = (status: number, body?: unknown) =>
      route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });
    if (path === "/api/v1/me") {
      return state.signedIn
        ? json(200, { id: "u1", email: "ayesha@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" })
        : json(401, { status: 401, code: "unauthenticated", title: "Unauthorized" });
    }
    if (path === "/api/v1/health") return json(200, { status: "ok", version: "0.1.0", environment: "test" });
    if (path === TERMS_PATH) return json(200, TERMS);
    if (path === "/api/v1/consents") {
      return json(200, [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }]);
    }
    if (path === "/api/v1/auth/login" && request.method() === "POST") {
      const body = request.postDataJSON() as { password?: string };
      if (body.password !== "correct horse battery staple") {
        return json(401, { status: 401, code: "unauthenticated" });
      }
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      state.signedIn = true;
      return json(204);
    }
    if (path === "/api/v1/auth/logout") {
      state.signedIn = false;
      return json(204);
    }
    return json(404, { status: 404, code: "not_found" });
  });
}

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
}

test("a signed-out visitor is sent to sign in, then back to the page they wanted", async ({ page }) => {
  const state = { signedIn: false };
  await mockApi(page, state);
  await page.goto("/documents");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fdocuments$/);
  await expectAccessible(page);

  await page.getByLabel("Email").fill("ayesha@example.edu");
  await page.getByLabel("Password").fill("wrong password");
  await page.getByRole("button", { name: "Sign in" }).click();
  // Next.js adds its own (empty) role=alert route announcer, so match by content.
  await expect(page.getByRole("alert").filter({ hasText: "Email or password is wrong." })).toBeVisible();

  await page.getByLabel("Password").fill("correct horse battery staple");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/documents$/);
  await expect(page.getByRole("heading", { level: 1, name: "Documents" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Documents" })).toHaveAttribute("aria-current", "page");
});

test("home shows the account, the synthetic badge and every section", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: /^Good (morning|afternoon|evening), Ayesha$/ })).toBeVisible();
  await expect(page.getByText("Synthetic account")).toBeVisible();
  await expect(page.getByText("Autonoetic is running · version 0.1.0")).toBeVisible();
  for (const name of ["Chat", "Documents", "Memory", "Calendar", "Connections", "Sources", "Settings"]) {
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name })).toBeVisible();
  }
  await expectAccessible(page);
});

test("signing out clears the session and returns to sign in", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  await page.goto("/");
  // Sign out lives in the account menu (redesign plan §6).
  await page.getByRole("button", { name: "Account: Ayesha" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
});

test("registration requires the product terms and is accessible", async ({ page }) => {
  await mockApi(page, { signedIn: false });
  await page.goto("/register");
  const terms = page.getByRole("region", { name: `Product terms v${TERMS.version}` });
  await expect(terms).toBeVisible();
  for (const paragraph of TERMS_PARAGRAPHS) await expect(terms).toContainText(paragraph); // shown in full
  await page.getByLabel("Display name").fill("Ayesha");
  await page.getByLabel("Email").fill("ayesha@example.edu");
  await page.getByLabel("Password").fill("a long enough passphrase");
  await expect(page.getByRole("button", { name: "Create account" })).toBeDisabled();
  await page.getByLabel("I accept the product terms (required)").check();
  await expect(page.getByRole("button", { name: "Create account" })).toBeEnabled();
  await expectAccessible(page);
});

test("the skip link is the first thing a keyboard reaches", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
});

test("an API outage shows a panel error with retry, not a blank page", async ({ page }) => {
  await page.route("**/api/v1/me", (route) =>
    route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ status: 503, code: "service_unavailable" }) }),
  );
  await page.goto("/");
  await expect(page.getByRole("alert").filter({ hasText: "Autonoetic couldn't load" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
});

test("pages carry a nonce-based CSP that the app itself never violates", async ({ page }) => {
  const violations: string[] = [];
  page.on("console", (message) => {
    if (/Content Security Policy/i.test(message.text())) violations.push(message.text());
  });
  await mockApi(page, { signedIn: false });
  const response = await page.goto("/sign-in");
  const headers = response?.headers() ?? {};
  expect(headers["content-security-policy"]).toMatch(/script-src 'self' 'nonce-[^']+' 'strict-dynamic'/);
  expect(headers["content-security-policy"]).toContain("frame-ancestors 'none'");
  expect(headers["x-frame-options"]).toBe("DENY");
  await page.getByLabel("Email").fill("ayesha@example.edu");
  await page.getByLabel("Password").fill("correct horse battery staple");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/sign-in/);
  expect(violations).toEqual([]);
});
