import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/**
 * MC4: information types and markers on Memory, chat answers and citations (REQ-4.10-03,
 * TC-4.10-02); confirm and pin a memory (REQ-4.11-04, REQ-4.11-08). The API is mocked.
 */

const ME = { id: "u1", email: "a@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];
const FACT_ID = "f0000000-0000-4000-8000-000000000001";
const ref = (n: number) => `0c1d1e1f-0000-4000-8000-00000000000${n}`;

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

async function mockApp(page: Page, extra: (route: Route, path: string, method: string) => Promise<boolean>) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (await extra(route, path, request.method())) return;
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

function version(extra: Record<string, unknown>) {
  return {
    id: "v1", value_display: "Saturday 14 March 2026, 09:00", value: null, info_type: "asserted_fact", claim_status: "current",
    claim_stability: "time_sensitive", verification: "unverified", retention_tier: "durable", confidence: 0.9,
    source_authority: "authoritative_issuer", selection_reason_code: "FIRST_EVIDENCE", selection_reason_detail: null,
    created_by: "system", evidence_time: "2026-01-06T05:00:00Z", valid_until: "2099-03-14T04:00:00Z", stale_after: null,
    evidence: [{ evidence_id: "ev1", document_id: "d1", document_title: "CS-401 syllabus", version_no: 1, quote: "Midterm: 14 March", role: "supports" }],
    ...extra,
  };
}

test("memory: information types and markers, confirm with If-Match, pin and unpin", async ({ page }) => {
  const state = { confirmed: false, pinned: false, rowVersion: 3, ifMatch: [] as (string | undefined)[] };
  const midterm = () => ({
    id: FACT_ID, subject: { id: "e1", name: "CS-401", entity_type: "project", is_self: false }, predicate: "event_time",
    qualifier: "midterm", group_status: "resolved", pinned: state.pinned, pinned_at: state.pinned ? "2026-02-02T05:00:00Z" : null,
    row_version: state.rowVersion,
    versions: state.confirmed
      ? [version({ claim_status: "superseded", selection_reason_code: "RESTATED_AS_CONFIRMED", confidence: 0.62 }),
         version({ id: "v2", verification: "user_confirmed", selection_reason_code: "USER_CONFIRMED", confidence: 0.62 })]
      : [version({ confidence: 0.62 })],
  });
  const others = [
    { id: "f2", subject: { id: "e1", name: "CS-401", entity_type: "project", is_self: false }, predicate: "prefers_format",
      qualifier: null, group_status: "resolved", pinned: true, pinned_at: "2026-02-01T05:00:00Z", row_version: 1,
      versions: [version({ id: "v3", value_display: "Slides before the lecture", info_type: "preference", source_authority: "user_explicit", valid_until: null })] },
    { id: "f3", subject: { id: "e1", name: "CS-401", entity_type: "project", is_self: false }, predicate: "project_status",
      qualifier: null, group_status: "resolved", pinned: false, pinned_at: null, row_version: 1,
      versions: [version({ id: "v4", value_display: "On track", info_type: "inference", source_authority: "derived_inference",
        valid_until: null, stale_after: "2026-01-01T00:00:00Z" })] },
  ];
  await mockApp(page, async (route, path, method) => {
    if (path === "/api/v1/memory/facts") return json(route, 200, [midterm(), ...others]).then(() => true);
    if (path === `/api/v1/memory/facts/${FACT_ID}` && method === "GET") return json(route, 200, midterm()).then(() => true);
    if (path.startsWith(`/api/v1/memory/facts/${FACT_ID}/`) && method === "POST") {
      expect(route.request().headers()["idempotency-key"]).toBeTruthy();
      state.ifMatch.push(route.request().headers()["if-match"]);
      if (path.endsWith("/confirm")) state.confirmed = true;
      if (path.endsWith("/pin")) state.pinned = true;
      if (path.endsWith("/unpin")) state.pinned = false;
      state.rowVersion += 1;
      return json(route, 200, midterm()).then(() => true);
    }
    if (path === "/api/v1/memory/confirmations" || path === "/api/v1/memory/commitments") return json(route, 200, []).then(() => true);
    return false;
  });

  await page.goto("/memory");
  const row = (name: string) => page.getByRole("listitem").filter({ has: page.getByRole("link", { name }) });
  await expect(row("CS-401 midterm · time").getByText("Stated fact")).toBeVisible();
  await expect(row("CS-401 midterm · time").getByText("Uncertain")).toBeVisible();
  await expect(row("CS-401 · preferred format").getByText("Preference")).toBeVisible();
  await expect(row("CS-401 · preferred format").getByText("Pinned")).toBeVisible();
  await expect(row("CS-401 · status").getByText("Inference")).toBeVisible();
  await expect(row("CS-401 · status").getByText("May be out of date")).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("link", { name: "CS-401 midterm · time" }).click();
  await expect(page.getByText("Stated fact: stated in a document or by you")).toBeVisible();
  await expect(page.getByText("Uncertain (62% confident)")).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Confirm it's right" }).click();
  await expect(page.getByText("You confirmed this value.")).toBeVisible();
  await expect(page.getByText("Confirmed by you", { exact: true })).toBeVisible();
  await expect(page.getByText("you confirmed this value", { exact: false }).first()).toBeVisible();

  await page.getByRole("button", { name: "Pin" }).click();
  await expect(page.getByRole("button", { name: "Unpin" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText(/^Pinned since/)).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Unpin" }).click();
  await expect(page.getByRole("button", { name: "Pin" })).toHaveAttribute("aria-pressed", "false");
  expect(state.ifMatch).toEqual(['"3"', '"4"', '"5"']);
});

test("chat: each statement and citation shows its information type and markers", async ({ page }) => {
  const claims = ["The review meeting is on Monday 9 March.", "The midterm is in Hall B.", "You need about 6 hours to prepare."];
  const citations = [
    { claim_index: 0, evidence_kind: "calendar_event", evidence_ref: ref(1), source_item_id: null, info_type: "observation", markers: [] },
    { claim_index: 1, evidence_kind: "fact_version", evidence_ref: ref(2), source_item_id: null, info_type: "asserted_fact", markers: ["stale"] },
    { claim_index: 2, evidence_kind: "fact_version", evidence_ref: ref(3), source_item_id: null, info_type: "inference", markers: ["uncertain", "conflict"] },
  ];
  await mockApp(page, async (route, path) => {
    if (path === "/api/v1/chat/sessions") return json(route, 200, [{ id: "s1", title: "This week", created_at: "2026-11-27T08:00:00Z" }]).then(() => true);
    if (path === "/api/v1/chat/sessions/s1/messages") {
      return json(route, 200, [
        { id: "q1", role: "user", content: "What is coming up?", condition: null, status: null, grounding: null, reason_code: null,
          created_at: "2026-11-27T08:00:00Z", claims: [], citations: [], trace: null },
        { id: "a1", role: "assistant", content: claims.join(" "), condition: "C", status: "answered", grounding: "pass", reason_code: null,
          created_at: "2026-11-27T08:00:01Z", claims, citations, trace: null },
      ]).then(() => true);
    }
    if (path === `/api/v1/evidence/fact_version/${ref(3)}`) {
      return json(route, 200, { kind: "fact_version", ref: ref(3), info_type: "inference", markers: ["uncertain", "conflict"],
        statement: "CS-401 preparation hours: about 6", claim_status: "disputed", verification: "unverified",
        source_authority: "derived_inference", spans: [] }).then(() => true);
    }
    return false;
  });

  await page.goto("/chat");
  const conversation = page.getByRole("region", { name: "Conversation" });
  await expect(conversation.getByText("Observation")).toBeVisible();
  await expect(conversation.getByText("Stated fact")).toBeVisible();
  await expect(conversation.getByText("Inference")).toBeVisible();
  await expect(conversation.getByText("May be out of date")).toBeVisible();
  await expect(conversation.getByText("Uncertain")).toBeVisible();
  await expect(conversation.getByText("Sources disagree")).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("button", { name: "Citation 3 (inference, uncertain, sources disagree): open the evidence" }).click();
  const drawer = page.getByRole("dialog", { name: "Evidence · Citation 3" });
  await expect(drawer.getByText("Inference")).toBeVisible();
  await expect(drawer.getByText("Uncertain")).toBeVisible();
  await expectAccessible(page);
});
