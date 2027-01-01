import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { TERMS, TERMS_PATH } from "./terms";

/** MVP1 1 screens against a small stateful API mock that follows the backend's rules. */

const UPLOAD = "11111111-1111-4111-8111-111111111111";
const PURPOSES = ["chat", "proactive", "planning", "actions", "research_export"] as const;
const DEFAULT_ALLOWED = new Set(["chat", "proactive", "planning"]);

// A version of the product terms before the current one (REQ-4.1-01: the terms are versioned).
const OLDER_TERMS = "1.0";

function makeState(termsVersion: string = TERMS.version) {
  return {
    permissions: Object.fromEntries(PURPOSES.map((p) => [p, DEFAULT_ALLOWED.has(p)])) as Record<string, boolean>,
    consents: [
      { id: "c1", consent_type: "product", version: termsVersion, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null as string | null },
    ],
    profile: {
      id: "u1",
      email: "ayesha@example.edu",
      display_name: "Ayesha",
      timezone: "Asia/Karachi",
      locale: "en",
      data_class: "synthetic",
      preferred_format: null as string | null,
      notification_mode: "balanced",
      quiet_hours: null as { start: string; end: string } | null,
      critical_opt_in: false,
      language_prefs: ["en"],
    },
    // The email digest (MVP3 M3-14): off until turned on, to the holder's verified address only.
    digest: {
      enabled: false,
      available: true,
      address: "ayesha@student.example.edu",
      address_verified: true,
      last_sent_at: null as string | null,
    },
    sessions: [
      { id: "s1", created_at: "2026-11-25T08:00:00Z", last_seen_at: "2026-11-25T09:00:00Z", expires_at: "2026-12-02T08:00:00Z", current: true },
      { id: "s2", created_at: "2026-11-20T08:00:00Z", last_seen_at: "2026-11-21T09:00:00Z", expires_at: "2026-11-27T08:00:00Z", current: false },
    ],
  };
}
type State = ReturnType<typeof makeState>;

// As the server counts it (migration 0063): an active consent to the current terms version.
const productActive = (s: State) =>
  s.consents.some((c) => c.consent_type === "product" && !c.withdrawn_at && c.version === TERMS.version);

function source(s: State) {
  const active = productActive(s);
  return {
    id: UPLOAD,
    source_type: "upload",
    display_name: "Uploaded documents",
    connection_status: "connected",
    retained_data_policy: "usable",
    retrieval_blocked_reason: "none",
    collection_started_at: "2026-11-20T08:00:00Z",
    permissions: s.permissions,
    eligible: Object.fromEntries(PURPOSES.map((p) => [p, active && s.permissions[p]])),
  };
}

// Explanation trust (MVP2 10): one week of suggestion ratings, no answer ratings yet.
const TRUST = {
  explanation_types: [
    { explanation_type: "answer", trust: 0.5, ratings: 0, convincing: 0, partial: 0, not_convincing: 0, weeks: [] },
    {
      explanation_type: "suggestion", trust: 0.625, ratings: 2, convincing: 1, partial: 1, not_convincing: 0,
      weeks: [{ week: "2026-11-23", trust: 0.625, ratings: 2, convincing: 1, partial: 1, not_convincing: 0 }],
    },
  ],
};

async function mockApi(page: Page, s: State) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    const json = (status: number, body?: unknown) =>
      route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });
    const consentRequired = () => json(403, { status: 403, code: "consent_required", detail: "accept the product-use terms to continue" });

    if (path === "/api/v1/me") {
      return json(200, { id: "u1", email: s.profile.email, display_name: s.profile.display_name, timezone: s.profile.timezone, data_class: "synthetic" });
    }
    if (path === "/api/v1/health") return json(200, { status: "ok", version: "0.1.0", environment: "test" });
    if (path === TERMS_PATH) return json(200, TERMS);
    if (path === "/api/v1/sources" && method === "GET") return productActive(s) ? json(200, [source(s)]) : consentRequired();
    const permission = path.match(/^\/api\/v1\/sources\/([^/]+)\/permissions\/([^/]+)\/(allow|deny)$/);
    if (permission && method === "POST") {
      if (!productActive(s)) return consentRequired();
      s.permissions[permission[2] ?? ""] = permission[3] === "allow";
      return json(200, source(s));
    }
    if (path === "/api/v1/profile" && method === "GET") return json(200, s.profile);
    if (path === "/api/v1/profile" && method === "PATCH") {
      Object.assign(s.profile, request.postDataJSON());
      return json(200, s.profile);
    }
    if (path === "/api/v1/digest" && method === "GET") return json(200, s.digest);
    if (path === "/api/v1/digest" && method === "PUT") {
      s.digest.enabled = (request.postDataJSON() as { enabled: boolean }).enabled;
      return json(200, s.digest);
    }
    if (path === "/api/v1/feedback/trust") return productActive(s) ? json(200, TRUST) : consentRequired();
    if (path === "/api/v1/sessions") return json(200, s.sessions);
    if (path === "/api/v1/sessions/revoke-others") {
      const count = s.sessions.filter((x) => !x.current).length;
      s.sessions = s.sessions.filter((x) => x.current);
      return json(200, { revoked: count });
    }
    if (path === "/api/v1/consents" && method === "GET") return json(200, s.consents);
    if (path === "/api/v1/consents" && method === "POST") {
      const body = request.postDataJSON() as { consent_type: string; version: string };
      // The server holds the terms (REQ-4.1-01): the client names the version it showed, no text.
      if (body.consent_type === "product") expect(body).toEqual({ consent_type: "product", version: TERMS.version });
      const consent = { id: `c${s.consents.length + 1}`, consent_type: body.consent_type, version: body.version, granted_at: "2026-11-25T11:00:00Z", withdrawn_at: null };
      s.consents.push(consent);
      return json(201, consent);
    }
    const withdraw = path.match(/^\/api\/v1\/consents\/([^/]+)\/withdraw$/);
    if (withdraw) {
      const consent = s.consents.find((c) => c.id === withdraw[1]);
      // Withdrawing the product terms withdraws every product consent still active.
      for (const c of s.consents) {
        if (c === consent || (consent?.consent_type === "product" && c.consent_type === "product" && !c.withdrawn_at)) {
          c.withdrawn_at = "2026-11-25T10:00:00Z";
        }
      }
      return json(204);
    }
    return json(404, { status: 404, code: "not_found" });
  });
}

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

test("sources: deny a purpose and see what the server now uses", async ({ page }) => {
  const state = makeState();
  await mockApi(page, state);
  await page.goto("/sources");
  await expect(page.getByRole("heading", { name: "Uploaded documents" })).toBeVisible();
  await expectAccessible(page);
  const chat = page.getByRole("row", { name: /^Chat/ });
  await expect(chat.getByText("In use")).toBeVisible();
  await chat.getByRole("switch").click();
  await expect(chat.getByText(/Not used: you haven't allowed it/)).toBeVisible();
  expect(state.permissions.chat).toBe(false);
  await chat.getByRole("switch").click();
  await expect(chat.getByText("In use")).toBeVisible();
});

test("settings: profile, sessions and consents are accessible and save", async ({ page }) => {
  const state = makeState();
  await mockApi(page, state);
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Profile" })).toBeVisible();
  await expect(page.getByText("This device")).toBeVisible();
  const trust = page.getByRole("region", { name: "Explanation trust" });
  await expect(trust.getByRole("region", { name: "Answers" })).toContainText("No ratings yet");
  await expect(trust.getByRole("region", { name: "Suggestions" })).toContainText(
    "Trust 63% from 2 ratings: 1 convincing, 1 partly convincing, 0 not convincing.",
  );
  await expect(trust.getByRole("table", { name: "Suggestions: trust week by week" })).toContainText("23 Nov 2026");
  await expectAccessible(page);

  await page.getByLabel("Display name").fill("Ayesha Malik");
  await expect(page.getByLabel("Roman Urdu")).toHaveCount(0); // English only
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  expect(state.profile.display_name).toBe("Ayesha Malik");
  expect(state.profile.language_prefs).toEqual(["en"]);

  const digest = page.getByRole("region", { name: "Email digest" });
  await expect(digest).toContainText("Sent only to you, at ayesha@student.example.edu.");
  await digest.getByRole("checkbox", { name: "Send me an email digest" }).check();
  await digest.getByRole("button", { name: "Save" }).click();
  await expect(digest.getByText("Saved.")).toBeVisible();
  expect(state.digest.enabled).toBe(true);

  await page.getByRole("button", { name: "Sign out all other sessions" }).click();
  await expect(page.getByText(/No other sessions\./)).toBeVisible();
});

test("withdrawing the product terms blocks data pages until they are accepted again", async ({ page }) => {
  const state = makeState();
  await mockApi(page, state);
  await page.goto("/settings#consents");
  await page.getByRole("button", { name: "Withdraw Product terms" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("stops using all of your data");
  await expectAccessible(page);
  await dialog.getByRole("button", { name: "Withdraw" }).click();

  await expect(page.getByText("You withdrew the product terms.")).toBeVisible(); // banner on every page
  await page.getByRole("link", { name: "Sources" }).first().click();
  await expect(page.getByText("Not available until you accept the product terms")).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("link", { name: "Review and accept the terms" }).click();
  await expect(page.getByRole("region", { name: `Product terms v${TERMS.version}` })).toBeVisible();
  await page.getByRole("button", { name: `Accept terms v${TERMS.version}` }).click();
  await expect(page.getByText("You withdrew the product terms.")).toHaveCount(0);
  await page.getByRole("link", { name: "Sources" }).first().click();
  await expect(page.getByRole("row", { name: /^Chat/ }).getByText("In use")).toBeVisible();
});

test("after the terms change, a user who accepted an older version accepts the new one first", async ({ page }) => {
  expect(TERMS.version).not.toBe(OLDER_TERMS);
  const state = makeState(OLDER_TERMS);
  await mockApi(page, state);
  await page.goto("/sources");

  // Data pages wait for the new version; the banner says the terms changed, not that they were withdrawn.
  await expect(page.getByText("The product terms changed.")).toBeVisible();
  await expect(page.getByText("You withdrew the product terms.")).toHaveCount(0);
  await expect(page.getByText("Not available until you accept the product terms")).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("link", { name: "Read and accept the new terms" }).click();
  const consents = page.locator("#consents");
  await expect(page.getByText("The product terms changed", { exact: true })).toBeVisible();
  await expect(consents.getByText(`Version ${OLDER_TERMS}`)).toBeVisible();
  await expect(consents.getByText("Older version")).toBeVisible();
  const region = page.getByRole("region", { name: `Product terms v${TERMS.version}` });
  await expect(region).toContainText(TERMS.text.split("\n")[0] ?? "");
  await expectAccessible(page);

  await page.getByRole("button", { name: `Accept terms v${TERMS.version}` }).click();
  await expect(page.getByText("The product terms changed.")).toHaveCount(0);
  expect(state.consents.map((c) => [c.version, c.withdrawn_at])).toEqual([
    [OLDER_TERMS, null],
    [TERMS.version, null],
  ]);
  await page.getByRole("link", { name: "Sources" }).first().click();
  await expect(page.getByRole("row", { name: /^Chat/ }).getByText("In use")).toBeVisible();
});
