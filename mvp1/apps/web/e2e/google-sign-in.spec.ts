import AxeBuilder from "@axe-core/playwright";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { TERMS, TERMS_PATH } from "./terms";

/**
 * AU1 "Continue with Google" against the mock OIDC identity provider's behaviour: the browser
 * leaves for the provider's authorize URL and comes back to /auth/google/callback with a code
 * and the state it was sent with. The API is mocked here like in the other specs; the API with
 * the real mock provider is covered by the backend integration suite (TC-4.1-07).
 */

const IDP = "http://localhost:8090";
const STATE = "state-e2e-0001";
const EMAIL = "ayesha.signin@example.edu";

type Outcome = "signed_in" | "signup_required" | "link_required";

function makeState(outcome: Outcome) {
  return {
    outcome,
    signedIn: false,
    authorizeQuery: null as URLSearchParams | null,
    callbackBody: null as unknown,
    signupBody: null as Record<string, unknown> | null,
    linkPasswords: [] as string[],
    startBody: null as unknown,
    google: [] as { id: string; email: string; linked_at: string; last_sign_in_at: string | null }[],
    unlinked: false,
  };
}
type State = ReturnType<typeof makeState>;

async function mockIdp(context: BrowserContext, s: State) {
  // What the mock provider's /oidc/authorize does for a consenting user: a 302 back with a code.
  await context.route(`${IDP}/oidc/authorize**`, (route) => {
    const query = new URL(route.request().url()).searchParams;
    s.authorizeQuery = query;
    const back = new URL(query.get("redirect_uri") ?? "");
    back.searchParams.set("code", "code-e2e-0001");
    back.searchParams.set("state", query.get("state") ?? "");
    return route.fulfill({ status: 302, headers: { location: back.toString() } });
  });
}

async function mockApi(page: Page, s: State, baseURL: string) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    const json = (status: number, body?: unknown) =>
      route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

    if (path === "/api/v1/me") {
      return s.signedIn
        ? json(200, { id: "u1", email: EMAIL, display_name: "Ayesha Test", timezone: "Asia/Karachi", data_class: "synthetic" })
        : json(401, { status: 401, code: "unauthenticated" });
    }
    if (path === "/api/v1/health") return json(200, { status: "ok", version: "0.1.0", environment: "test" });
    if (path === TERMS_PATH) return json(200, TERMS);
    if (path === "/api/v1/consents") {
      return json(200, [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-12-13T08:00:00Z", withdrawn_at: null }]);
    }
    if (path === "/api/v1/auth/google/start" && method === "POST") {
      s.startBody = request.postDataJSON();
      const url = new URL(`${IDP}/oidc/authorize`);
      url.search = new URLSearchParams({
        client_id: "mock-signin-client-id",
        redirect_uri: `${baseURL}/auth/google/callback`,
        response_type: "code",
        scope: "openid email profile",
        state: STATE,
        nonce: "nonce-e2e-0001",
        code_challenge: "challenge-e2e-0001",
        code_challenge_method: "S256",
        prompt: "select_account",
      }).toString();
      return json(200, { authorization_url: url.toString() });
    }
    if (path === "/api/v1/auth/google" && method === "POST") {
      s.callbackBody = request.postDataJSON();
      if (s.outcome === "signed_in") {
        s.signedIn = true;
        return json(200, { outcome: "signed_in", email: EMAIL, display_name: "Ayesha Test", next: "/settings" });
      }
      return json(200, { outcome: s.outcome, email: EMAIL, display_name: "Ayesha Test", next: null });
    }
    if (path === "/api/v1/auth/google/signup" && method === "POST") {
      s.signupBody = request.postDataJSON() as Record<string, unknown>;
      s.signedIn = true;
      return json(201, { user_id: "u1" });
    }
    if (path === "/api/v1/auth/google/link" && method === "POST") {
      const { password } = request.postDataJSON() as { password: string };
      s.linkPasswords.push(password);
      if (password !== "correct horse battery staple") return json(401, { status: 401, code: "unauthenticated" });
      s.signedIn = true;
      return json(204);
    }
    if (path === "/api/v1/auth/sign-in-methods") {
      return json(200, { password_set: true, google: s.unlinked ? [] : s.google });
    }
    const unlink = path.match(/^\/api\/v1\/auth\/google\/identities\/([^/]+)\/unlink$/);
    if (unlink && method === "POST") {
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      s.unlinked = true;
      return json(204);
    }
    if (path === "/api/v1/profile") {
      return json(200, {
        id: "u1", email: EMAIL, display_name: "Ayesha Test", timezone: "Asia/Karachi", locale: "en",
        data_class: "synthetic", preferred_format: null, notification_mode: "balanced", quiet_hours: null,
        critical_opt_in: false, language_prefs: ["en"],
      });
    }
    if (path === "/api/v1/sessions") {
      return json(200, [{ id: "s1", created_at: "2026-12-13T08:00:00Z", last_seen_at: "2026-12-13T08:00:00Z", expires_at: "2026-12-20T08:00:00Z", current: true }]);
    }
    return json(404, { status: 404, code: "not_found" });
  });
}

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

test("Continue with Google signs a returning person in and keeps where they were going", async ({ page, context, baseURL }) => {
  const s = makeState("signed_in");
  s.google = [{ id: "g1", email: EMAIL, linked_at: "2026-12-10T08:00:00Z", last_sign_in_at: "2026-12-13T08:00:00Z" }];
  await mockIdp(context, s);
  await mockApi(page, s, baseURL ?? "");
  await page.goto("/sign-in?next=/settings");
  await expect(page.getByRole("button", { name: "Continue with Google" })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Continue with Google" }).click();
  // The page itself, not just a URL ending in "/settings": "/sign-in?next=/settings" ends that
  // way too, so a regex would pass before the browser has been to Google and back.
  await expect(page).toHaveURL((url) => url.pathname === "/settings");
  expect(s.startBody).toEqual({ next: "/settings" });
  // Sign-in asks the provider for identity only, never a connector scope.
  expect(s.authorizeQuery?.get("scope")).toBe("openid email profile");
  expect(s.authorizeQuery?.get("code_challenge_method")).toBe("S256");
  expect(s.authorizeQuery?.get("access_type")).toBeNull();
  expect(s.callbackBody).toEqual({ code: "code-e2e-0001", state: STATE });
  // Settings shows the linked identity and unlinks it with the password.
  const methods = page.locator("#sign-in-methods");
  await expect(methods.getByText(new RegExp(`${EMAIL.replace(/\./g, "\\.")} · linked`))).toBeVisible();
  await expectAccessible(page);
  await methods.getByRole("button", { name: `Unlink ${EMAIL}` }).click();
  await methods.getByLabel("Your Autonoetic password").fill("correct horse battery staple");
  await methods.getByRole("button", { name: "Unlink Google" }).click();
  await expect(methods.getByText("Not linked.")).toBeVisible();
});

test("a new person accepts the product terms before the account exists", async ({ page, context, baseURL }) => {
  const s = makeState("signup_required");
  await mockIdp(context, s);
  await mockApi(page, s, baseURL ?? "");
  await page.goto("/register");
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
  await expect(page.getByText(EMAIL)).toBeVisible();
  await expect(page.getByLabel("Display name")).toHaveValue("Ayesha Test");
  await expectAccessible(page);
  await expect(page.getByRole("button", { name: "Create account" })).toBeDisabled();
  await page.getByLabel("I accept the product terms (required)").check();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/$/);
  expect(s.signupBody).toMatchObject({ display_name: "Ayesha Test", accept_product_consent: true, product_consent_version: TERMS.version });
  expect(s.signupBody).not.toHaveProperty("product_consent_text"); // the server holds the terms
});

test("an existing email is linked only with its password", async ({ page, context, baseURL }) => {
  const s = makeState("link_required");
  await mockIdp(context, s);
  await mockApi(page, s, baseURL ?? "");
  await page.goto("/sign-in");
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page.getByRole("heading", { name: "Link your Google account" })).toBeVisible();
  await expectAccessible(page);
  await page.getByLabel("Password").fill("wrong password");
  await page.getByRole("button", { name: "Link and sign in" }).click();
  await expect(page.getByText("That password is wrong.")).toBeVisible();
  expect(s.signedIn).toBe(false);
  await page.getByLabel("Password").fill("correct horse battery staple");
  await page.getByRole("button", { name: "Link and sign in" }).click();
  await expect(page).toHaveURL(/\/$/);
  expect(s.linkPasswords).toEqual(["wrong password", "correct horse battery staple"]);
});

test("cancelling at Google comes back with a way to try again", async ({ page }) => {
  await page.goto(`/auth/google/callback?error=access_denied&state=${STATE}`);
  await expect(page.getByText("You cancelled signing in with Google.")).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("link", { name: "Back to sign in" }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
});
