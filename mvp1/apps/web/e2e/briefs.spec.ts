import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/**
 * MVP2 8 briefs in the browser (REQ-4.12-*, wireframes §14): "Prepare me" on a calendar event
 * makes a brief and opens it; every item carries citation chips; "Not used in this brief" is
 * always shown; feedback is recorded per section, per citation, as "convincing" and as
 * "something missing"; an outdated brief says why and regenerates. The API is mocked.
 */

const ME = { id: "u1", email: "hira@example.edu", display_name: "Hira", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];

const EVENT = "a0000000-0000-4000-8000-000000000001";
const FIRST = "b0000000-0000-4000-8000-000000000001";
const SECOND = "b0000000-0000-4000-8000-000000000002";
const PROJECT = "e0000000-0000-4000-8000-000000000001";
const SARA = "e0000000-0000-4000-8000-000000000002";
const CAL = "c0000000-0000-4000-8000-000000000001";
const PLAN = "c0000000-0000-4000-8000-000000000002";
const V1 = "c0000000-0000-4000-8000-000000000003";
const V2 = "c0000000-0000-4000-8000-000000000004";
const MAIL = "c0000000-0000-4000-8000-000000000005";

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

function brief(id: string, status: string, start: string, extra: Record<string, unknown> = {}) {
  return {
    title: "StudySync review", event_start_at: start, deliver_at: null, outdated_reason: null, replaced_by: null,
    window_start: "2025-12-01T00:00:00Z",
    citations: [
      { evidence_id: CAL, kind: "calendar_event", label: "Source", history: false },
      { evidence_id: PLAN, kind: "chunk", label: "project plan.txt", history: false },
      { evidence_id: V1, kind: "fact_version", label: "project plan.txt", history: true },
      { evidence_id: V2, kind: "fact_version", label: "project plan.txt", history: false },
      { evidence_id: MAIL, kind: "chunk", label: "vendor notes.txt", history: false },
    ],
    feedback: { section_ratings: {}, citations: {}, convincing: null, missing_reports: 0 },
    ...extra,
    brief: {
      schema_version: "1.0", brief_id: id, calendar_event_id: EVENT, project_entity_id: PROJECT, status,
      generation_mode: "model", generated_at: "2026-01-05T08:00:00Z", outdated_at: null, agent_run_id: null,
      config_version: "brief-1", slot_status: {}, confidence: { entity: 0.9, evidence: 0.9, freshness: 0.9 },
      meeting_purpose: { text: "Quarterly review of the StudySync pilot", evidence_ids: [CAL], confidence: null },
      participants: [{ entity_id: SARA, display_name: "Sara Ahmed", role_context: "project coordinator", evidence_ids: [PLAN], identity_confidence: 0.95, last_interaction: null }],
      project_state: { project_entity_id: PROJECT, summary: "Pilot in testing", status: null, evidence_ids: [PLAN], milestones: [] },
      changes_since_last: [{ change_kind: "fact_version", description: "Go-live moved 10 Dec → 12 Dec", before_version_id: V1, after_version_id: V2, changed_at: "2025-12-03T00:00:00Z", evidence_ids: [V1, V2] }],
      commitments: [{ action: "Send the vendor quote", owner_entity_id: SARA, counterparty_entity_id: null, due: "2026-01-08", due_precision: "day", status: "open", uncertain: false, commitment_id: null, evidence_ids: [MAIL] }],
      deadlines: [{ subject: "Go-live", due: "2025-12-12", precision: "day", evidence_ids: [V2] }],
      documents_to_review: [{ document_version_id: "d0000000-0000-4000-8000-000000000001", why: "project plan.txt: the milestone changed", evidence_ids: [PLAN] }],
      talking_points: [{ text: "Confirm the new go-live date", evidence_ids: [V2], confidence: null }],
      questions: [{ text: "Which budget is current: PKR 1.2 M or 1.5 M?", reason: "conflict", evidence_ids: [PLAN, MAIL] }],
      narrative: null,
      missing_access: [
        { source_type: "google_drive", reason: "not_connected", detail: null, effect: "Drive files not considered" },
        { source_type: "gmail", reason: "not_connected", detail: null, effect: "emails not considered" },
      ],
    },
  };
}

test("Prepare me on a calendar event opens a cited brief; feedback, outdated and regenerate work", async ({ page }) => {
  const start = new Date();
  start.setHours(15, 0, 0, 0);
  const startAt = start.toISOString();
  const state = { live: FIRST, outdated: false, posts: [] as unknown[], feedback: [] as unknown[] };
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/notifications") return json(route, 200, { items: [], unread: 0 });
    if (path === "/api/v1/connections") {
      return json(route, 200, [{
        id: "acc1", provider: "google", display_email: "hira@example.edu", status: "connected", oauth_mode: "testing",
        reauth_by: "2026-12-02T08:00:00Z", scopes: [], selection_consent: { version: "1.0", text: "Autonoetic may read the events of this calendar." },
        calendars: [{ calendar_id: "primary", display_name: "hira@example.edu", primary: true, access_role: "owner", time_zone: "Asia/Karachi",
          selected: true, source_id: "s1", sync: { state: "up_to_date", error_code: null, last_success_at: new Date().toISOString(), last_attempt_at: null, next_sync_at: null, events: 1 } }],
      }]);
    }
    if (path === "/api/v1/calendar/events") {
      return json(route, 200, [{
        id: EVENT, source_id: "s1", calendar: "hira@example.edu", title: "StudySync review", location: null, status: "confirmed",
        all_day: false, start_at: startAt, end_at: new Date(start.getTime() + 3600_000).toISOString(), start_date: null, end_date: null,
        time_zone: "Asia/Karachi", recurrence: [], recurring_event_id: null, original_start_at: null, original_start_date: null,
      }]);
    }
    if (path === "/api/v1/briefs" && method === "POST") {
      state.posts.push(request.postDataJSON());
      state.live = state.posts.length === 1 ? FIRST : SECOND;
      state.outdated = false;
      return json(route, 201, brief(state.live, "generated", startAt));
    }
    if (path === "/api/v1/briefs" && method === "GET") return json(route, 200, []);
    const one = path.match(/^\/api\/v1\/briefs\/([^/]+)(\/feedback)?$/);
    if (one) {
      const [, id, feedback] = one;
      if (feedback) {
        state.feedback.push(request.postDataJSON());
        return json(route, 201, { id: `f${state.feedback.length}`, kind: "x", created_at: new Date().toISOString() });
      }
      if (id === FIRST && state.outdated) {
        return json(route, 200, brief(FIRST, "outdated", startAt, { outdated_reason: "new_version" }));
      }
      return json(route, 200, brief(id!, "viewed", startAt));
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });

  await page.goto("/calendar");
  await page.getByRole("button", { name: "Prepare me for StudySync review" }).click();
  await expect(page).toHaveURL(new RegExp(`/briefs/${FIRST}$`));
  expect(state.posts).toEqual([{ event_id: EVENT, project_id: null }]);
  await expect(page.getByRole("heading", { level: 1, name: /^Brief · StudySync review · / })).toBeVisible();

  // Every item carries a chip; the participant shows only a cited role.
  const people = page.getByRole("region", { name: "Participants" });
  await expect(people.getByRole("listitem")).toHaveText("Sara Ahmed — project coordinator⟦2⟧");
  for (const name of ["Changes since Mon 1 Dec 2025", "Commitments", "Deadlines", "Documents to review", "Talking points", "Questions"]) {
    for (const item of await page.getByRole("region", { name }).getByRole("listitem").all()) {
      await expect(item.getByRole("button", { name: /^Citation \d/ }).first()).toBeVisible();
    }
  }
  const notUsed = page.getByRole("region", { name: "Not used in this brief" });
  await expect(notUsed).toContainText("Google Drive — not connected: Drive files not considered");
  await expect(notUsed).toContainText("Gmail — not connected: emails not considered");
  await expectAccessible(page);

  await page.getByRole("combobox", { name: "Questions" }).selectOption("5");
  await expect(page.getByText("Saved: Questions rated 5 of 5.")).toBeVisible();
  await page.getByRole("button", { name: "Citation 2 relevant", exact: true }).click();
  await expect(page.getByText("Saved: citation 2 was relevant.")).toBeVisible();
  await page.getByRole("button", { name: "No", exact: true }).click();
  await expect(page.getByText("Saved: thank you.")).toBeVisible();
  expect(state.feedback).toEqual([
    { kind: "section_usefulness", section: "questions", rating: 5 },
    { kind: "citation_relevance", evidence_id: PLAN, relevant: true },
    { kind: "convincing", convincing: false },
  ]);

  // A newer document version arrives: the brief says it is outdated and regenerates.
  state.outdated = true;
  await page.reload();
  await expect(page.getByText("A newer version of a document it cites arrived. This brief is outdated.")).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Regenerate the brief for StudySync review" }).click();
  await expect(page).toHaveURL(new RegExp(`/briefs/${SECOND}$`));
  await expect(page.getByText("Viewed")).toBeVisible();
});
