import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/**
 * MVP2 6 Why / Why-not in the browser (REQ-4.10-05 to -07, REQ-4.8-09; wireframes §15): the
 * disclosures under an answer, "Why this answer?" with the evidence used (a flagged item with
 * its warning), graph paths with a citation on every edge, the retrievers and the
 * graph_unavailable line, and a Why-not that shows only the recorded earlier value and reason.
 * The API is mocked in the browser.
 */

const ME = { id: "u1", email: "hira@example.edu", display_name: "Hira", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];
const PLAN = "0c1d1e1f-0000-4000-8000-000000000001";
const EMAIL = "0c1d1e1f-0000-4000-8000-000000000002";
const FACT = "0c1d1e1f-0000-4000-8000-000000000003";
const OLD = "0c1d1e1f-0000-4000-8000-000000000004";
const PLAN_V1 = "0c1d1e1f-0000-4000-8000-000000000005";

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

const message = (id: string, role: "user" | "assistant", extra: object = {}) => ({
  id, role, content: "", condition: role === "assistant" ? "C" : null, status: role === "assistant" ? "answered" : null,
  grounding: role === "assistant" ? "pass" : null, reason_code: null, created_at: "2026-12-13T08:00:00Z", claims: [], citations: [],
  trace: null, ...extra,
});

const MESSAGES = [
  message("q1", "user", { content: "When is StudySync go-live?" }),
  message("a1", "assistant", {
    content: "StudySync go-live is on 12 December.",
    claims: ["StudySync go-live is on 12 December."],
    citations: [{ claim_index: 0, evidence_kind: "fact_version", evidence_ref: FACT, source_item_id: null, info_type: "asserted_fact", markers: [] }],
    disclosures: ["missing_access"],
    flags: ["graph_unavailable"],
  }),
];

const node = (n: string, name: string, label: string) => ({ id: `0c1d1e1f-0000-4000-8000-0000000001${n}`, name, label });

const EXPLANATION = {
  message_id: "a1",
  status: "answered",
  claims: [{ index: 0, text: "StudySync go-live is on 12 December.", labels: ["E1"], flagged_only: false }],
  evidence: [
    { label: "E1", kind: "fact_version", ref: FACT, cited: true, title: "StudySync · go-live: 12 December", source_type: "drive",
      authority: "authoritative_issuer", freshness_state: "fresh", info_type: "asserted_fact", reasons: ["retrieved_by_graph"],
      retrievers: ["structured", "graph"], flagged: false, untrusted: false, warning: null },
    { label: "E2", kind: "chunk", ref: PLAN, cited: false, title: "Project plan", version_no: 2, is_current_version: true,
      source_type: "drive", authority: "authoritative_issuer", freshness_state: "fresh", reasons: ["retrieved_by_keyword"],
      retrievers: ["keyword"], flagged: false, untrusted: false, warning: null },
    { label: "E3", kind: "chunk", ref: EMAIL, cited: false, title: "Email from Sara Ahmed", version_no: 1, is_current_version: true,
      source_type: "gmail", authority: null, freshness_state: "fresh", reasons: ["injection_flagged"], retrievers: ["keyword"],
      flagged: true, untrusted: true, warning: "injection_flagged" },
  ],
  withheld: 0,
  paths: [
    { via: "postgres", steps: [
      { rel: "WORKS_ON", source: node("01", "You", "Person"), target: node("02", "StudySync", "Project"), claim_status: "current",
        citations: [{ kind: "chunk", ref: PLAN, label: "E2" }] },
    ] },
  ],
  paths_dropped: 0,
  retrievers: ["structured", "keyword", "semantic", "graph"],
  flags: ["graph_unavailable"],
  disclosures: ["missing_access"],
  blocked: [{ reason: "excluded", unit: "source", count: 1 }],
  why_not: [{ label: "E1", kind: "fact_version", ref: FACT }],
  model_calls: 0,
};

const WHY_NOT = {
  kind: "fact_version",
  ref: FACT,
  chosen: { value: "12 December", claim_status: "current", reason_code: "NEWER_EQUAL_AUTHORITY" },
  alternatives: [
    { kind: "fact_version", ref: OLD, relation: "replaced", reason_code: "NEWER_EQUAL_AUTHORITY", value: "10 December",
      claim_status: "superseded", by_you: false,
      sources: [{ kind: "chunk", ref: PLAN_V1, title: "Project plan", version_no: 1, is_current_version: false }] },
  ],
  model_calls: 0,
};

const SPAN = (ref: string, version: number, current: boolean) => ({
  kind: "chunk", ref, info_type: "asserted_fact", markers: [], spans: [{
    document_id: "d1", title: "Project plan", version_no: version, is_current_version: current, added_at: "2026-12-08T08:00:00Z",
    page: null, text: `Go-live: ${current ? "12" : "10"} December`, highlight_start: 0, highlight_end: 8 }],
});

async function mockApp(page: Page, asked: string[]) {
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    asked.push(path);
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/notifications") return json(route, 200, { items: [], unread: 0 });
    if (path === "/api/v1/chat/sessions") return json(route, 200, [{ id: "s1", title: "Go-live", created_at: "2026-12-13T08:00:00Z" }]);
    if (path === "/api/v1/chat/sessions/s1/messages") return json(route, 200, MESSAGES);
    if (path === "/api/v1/answers/a1/explanation") return json(route, 200, EXPLANATION);
    if (path === `/api/v1/why-not/fact_version/${FACT}`) return json(route, 200, WHY_NOT);
    if (path === `/api/v1/evidence/chunk/${PLAN_V1}`) return json(route, 200, SPAN(PLAN_V1, 1, false));
    if (path === `/api/v1/evidence/chunk/${PLAN}`) return json(route, 200, SPAN(PLAN, 2, true));
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

test("Why this answer: evidence with warnings, cited paths, the graph flag and a recorded Why-not", async ({ page }) => {
  const asked: string[] = [];
  await mockApp(page, asked);
  await page.goto("/chat");

  const about = page.getByRole("list", { name: "About this answer" });
  await expect(about.getByText(/Some of your sources could not be used/)).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("button", { name: "Why this answer?" }).click();
  const panel = page.getByRole("dialog", { name: "Why this answer" });
  await expect(panel.getByRole("heading", { name: "Evidence used" })).toBeVisible();
  await expect(panel.getByText("Project plan v2 (Drive) · current · an official document")).toBeVisible();
  await expect(panel.getByText("Flagged: contains instructions; not used as the only support.")).toBeVisible();
  const paths = panel.getByRole("heading", { name: "How the pieces connect" }).locator("..");
  await expect(paths.getByText("works on")).toBeVisible();
  await expect(paths.getByRole("button", { name: "Evidence E2: open it" })).toBeVisible();
  await expect(panel.getByText("Retrievers: structured · keyword · semantic · graph")).toBeVisible();
  await expect(panel.getByText("(graph unavailable: answered from PostgreSQL paths)")).toBeVisible();
  expect(asked.some((p) => p.startsWith("/api/v1/why-not"))).toBe(false);
  await expectAccessible(page);

  await panel.getByRole("button", { name: /Why not something else\? \(E1\)/ }).click();
  await expect(panel.getByText("“10 December” is the earlier version, replaced. Recorded reason: newer information.")).toBeVisible();
  await expect(panel.getByRole("button", { name: "Why not 10 December?" })).toHaveAttribute("aria-expanded", "true");
  await expectAccessible(page);

  // A Why-not source opens in the evidence inspector, marked as the earlier version.
  await panel.getByRole("button", { name: "Evidence Project plan v1: open it" }).click();
  await expect(page.getByRole("dialog", { name: "Why this answer" })).toBeHidden();
  const inspector = page.getByRole("dialog", { name: /Evidence/ });
  await expect(inspector.getByText("Earlier version")).toBeVisible();
  await expectAccessible(page);
});

test("Why this answer is keyboard operable and closes with Escape", async ({ page }) => {
  await mockApp(page, []);
  await page.goto("/chat");
  const why = page.getByRole("button", { name: "Why this answer?" });
  await why.focus();
  await page.keyboard.press("Enter");
  const panel = page.getByRole("dialog", { name: "Why this answer" });
  await expect(panel.getByRole("heading", { name: "Evidence used" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
});
