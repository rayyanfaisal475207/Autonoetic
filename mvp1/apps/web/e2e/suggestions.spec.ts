import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/** The suggestion card on Home and the Suggestions page, against a stateful API mock (MVP1 10). */

const ME = { id: "u1", email: "a@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];
const ID = "5a000000-0000-4000-8000-000000000001";
const REF = "0c1d1e1f-0000-4000-8000-000000000002";
const PROFILE = { display_name: "Ayesha", timezone: "Asia/Karachi", preferred_format: null, notification_mode: "balanced",
  quiet_hours: {}, critical_opt_in: false, language_prefs: ["en"], row_version: 1 };

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

function card(extra: object = {}) {
  return {
    id: ID, rule: "deadline_at_risk", title: "FYP Proposal proposal submission is due Thursday 8 January 17:00",
    body: "Your sources state the deadline as Thursday 8 January 2026, 17:00.", why_now: "Why now: it is due in 30 h.",
    action_label: "See what I know", action_href: "/memory/f1", status: "shown", status_reason: null, score: 0.78,
    components: {}, requested: false, due_at: "2026-01-08T12:00:00Z", delivered_at: "2026-01-07T06:00:00Z", snoozed_until: null,
    citations: [{ label: "FYP Proposal proposal submission: Thursday 8 January 2026, 17:00", evidence_kind: "fact_version", evidence_ref: REF }],
    action_affordance: null, delivery_band: null, as_question: false,
    why: { score: 0.78, components: [{ name: "urgency", label: "Urgency", weight: 0.075, value: 0.9, contribution: 0.0675, evidence: [] }],
      need_confidence: null, timing_confidence: null, duplicate_risk: null, action_safety_confidence: null, delivery_band: null },
    why_not: null,
    ...extra,
  };
}

async function mockApp(page: Page, state: { shown: boolean; withdrawn: boolean; feedback: object[]; undone?: string[] }) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/health") return json(route, 200, { status: "ok", version: "0.1.0", environment: "test" });
    if (path === "/api/v1/profile") return json(route, 200, PROFILE);
    if (path === "/api/v1/suggestions/current") {
      if (state.withdrawn) return json(route, 200, { suggestion: null, reason: "budget" });
      return json(route, 200, state.shown ? { suggestion: card(), reason: "shown" } : { suggestion: null, reason: "nothing_due" });
    }
    if (path === "/api/v1/suggestions/suggest-now" && method === "POST") {
      state.shown = true;
      return json(route, 200, { suggestion: card({ requested: true }), reason: "shown" });
    }
    if (path === "/api/v1/suggestions") {
      if (state.withdrawn) {
        return json(route, 200, [card({ status: "withdrawn", status_reason: "evidence_deleted", title: "Withdrawn suggestion",
          body: "A source it cited was deleted.", why_now: "It is no longer shown.", citations: [], action_href: null, action_label: null })]);
      }
      return json(route, 200, state.shown ? [card()] : []);
    }
    if (path === `/api/v1/evidence/fact_version/${REF}`) {
      if (state.withdrawn) return json(route, 404, { status: 404, code: "not_found", detail: "This evidence is no longer available." });
      return json(route, 200, { kind: "fact_version", ref: REF, statement: "FYP Proposal proposal submission: Thursday 8 January 2026, 17:00",
        calendar: null, starts: null, location: null, event_status: null,
        spans: [{ document_id: "d1", title: "FYP proposal.txt", version_no: 1, page: null, added_at: "2026-01-05T09:00:00Z",
          is_current_version: true, text: "FYP Proposal\n\nThe proposal submission deadline is Thursday 8 January 2026, 17:00.",
          highlight_start: 14, highlight_end: 82 }] });
    }
    if (path === "/api/v1/feedback" && method === "POST") {
      const body = request.postDataJSON() as { feedback_type: string };
      state.feedback.push(body);
      const rating = ["convincing", "partial", "not_convincing"].includes(body.feedback_type);
      return json(route, 200, { id: `fb${state.feedback.length}`, target_type: "suggestion", target_id: ID,
        feedback_type: body.feedback_type, handler_status: "applied", result: {}, replayed: false,
        undo_until: rating ? new Date(Date.now() + 10 * 60_000).toISOString() : null });
    }
    const undo = /^\/api\/v1\/feedback\/([^/]+)\/undo$/.exec(path);
    if (undo && method === "POST") {
      state.undone?.push(undo[1]!);
      return json(route, 200, { id: "u1", target_type: "suggestion", target_id: ID, feedback_type: "undo",
        handler_status: "applied", result: { undone_id: undo[1], restored: null, trust: 0.5 }, replayed: false });
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

test("Home stays silent until there is a card; Suggest now shows one with its evidence and controls", async ({ page }) => {
  const state = { shown: false, withdrawn: false, feedback: [] as object[], undone: [] as string[] };
  await mockApp(page, state);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: /^Good (morning|afternoon|evening), Ayesha$/ })).toBeVisible();
  await expect(page.getByText(/^Suggestion ·/)).toHaveCount(0);

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Suggestions" }).click();
  await expect(page.getByText("Nothing needs your attention right now.")).toBeVisible();
  await expect(page.getByText(/Mode: Balanced/)).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("button", { name: "Suggest now" }).click();
  const region = page.getByRole("region", { name: /FYP Proposal proposal submission is due/ });
  await expect(region.getByText("Why now: it is due in 30 h.")).toBeVisible();
  await region.getByRole("button", { name: /Citation 1/ }).click();
  const drawer = page.getByRole("dialog", { name: "Evidence · Citation 1" });
  await expect(drawer.locator("mark")).toHaveText("The proposal submission deadline is Thursday 8 January 2026, 17:00.");
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();

  await region.getByRole("button", { name: "Yes" }).click();
  await expect(region.getByText("Thanks, noted: convincing.")).toBeVisible();
  // The rating can be undone for ten minutes (MVP2 10); the question is asked again.
  await expectAccessible(page);
  await region.getByRole("button", { name: "Undo your rating of this suggestion" }).click();
  await expect(region.getByText("Undone. You haven't rated this suggestion.")).toBeVisible();
  expect(state.undone).toEqual(["fb1"]);
  await region.getByRole("button", { name: "Yes" }).click();
  await expect(region.getByText("Thanks, noted: convincing.")).toBeVisible();
  await region.getByRole("button", { name: "Don't suggest this" }).click();
  await region.getByRole("group", { name: "Why not?" }).getByRole("button", { name: "Wrong time" }).click();
  await expect(region.getByText("Okay, this won't be suggested again.")).toBeVisible();
  expect(state.feedback).toEqual([
    { target_type: "suggestion", target_id: ID, feedback_type: "convincing" },
    { target_type: "suggestion", target_id: ID, feedback_type: "convincing" },
    { target_type: "suggestion", target_id: ID, feedback_type: "dismiss", reason: "wrong_time" },
  ]);
  await expectAccessible(page);

  // On Home the session's card is shown above the sections.
  await page.goto("/");
  await expect(page.getByRole("region", { name: /FYP Proposal proposal submission is due/ })).toBeVisible();
});

test("a withdrawn card is gone, its history keeps no source text and its evidence is unavailable", async ({ page }) => {
  const state = { shown: true, withdrawn: true, feedback: [] as object[] };
  await mockApp(page, state);
  await page.goto("/suggestions");
  await expect(page.getByText("You've already had this session's suggestion.")).toBeVisible();
  const history = page.getByRole("region", { name: "History" });
  await expect(history.getByText("Withdrawn suggestion")).toBeVisible();
  await expect(history.getByText(/A source it cited was deleted/)).toBeVisible();
  await expect(history.getByText(/FYP/)).toHaveCount(0);
  await expectAccessible(page);
});
