import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/**
 * MVP2 7 conflict cards in the browser (REQ-4.11-07, REQ-4.19-03, REQ-4.7-17; TC-4.11-05;
 * wireframes §12): every value with its source, authority, time and quote, the reason the
 * current one is current, a choice that becomes the user's correction with the version it
 * read, the card moving to Resolved with its history, and an undo that reopens it. The API
 * is mocked in the browser by a small model of one budget card.
 */

const ME_USER = { id: "u1", email: "hira@example.edu", display_name: "Hira", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];

const CARD = "a1000000-0000-4000-8000-000000000001";
const REOPENED = "a1000000-0000-4000-8000-000000000002";
const SOW = "b1000000-0000-4000-8000-000000000001";
const NOTES = "b1000000-0000-4000-8000-000000000002";
const CORRECTION = "f1000000-0000-4000-8000-000000000001";

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

function version(id: string, value: string, current: boolean, extra: Record<string, unknown>) {
  return {
    id, value_display: value, is_current: current, claim_status: current ? "current" : "superseded",
    verification: "verified", created_by: "extraction", selection_reason_detail: null, ...extra,
  };
}

const sow = (current: boolean) =>
  version(SOW, "PKR 1.2 M", current, {
    source_authority: "authoritative_issuer", selection_reason_code: "HIGHER_AUTHORITY", evidence_time: "2026-12-09T11:00:00Z",
    sources: [{ document_id: "d1", document_title: "Signed SOW v2", copies: 1, evidence: [
      { evidence_id: "ev1", document_id: "d1", document_title: "Signed SOW v2", quote: "Total budget: PKR 1.2 M", role: "supports", version_no: 1 }] }],
  });

const notes = version(NOTES, "PKR 1.5 M", false, {
  source_authority: "direct_participant", selection_reason_code: "FIRST_EVIDENCE", evidence_time: "2026-12-09T09:00:00Z",
  sources: [{ document_id: "d2", document_title: "Review meeting notes", copies: 2, evidence: [
    { evidence_id: "ev2", document_id: "d2", document_title: "Review meeting notes", quote: "We agreed the budget is PKR 1.5 M", role: "supports", version_no: 1 }] }],
});

/** One budget card: open, then resolved by the user's choice, then reopened by an undo. */
class Board {
  stage: "open" | "resolved" | "reopened" = "open";
  rowVersion = 3;
  writes: { path: string; body: unknown; ifMatch: string | undefined }[] = [];

  card() {
    const common = {
      fact_id: "fa000000-0000-4000-8000-000000000001", predicate: "budget", qualifier: null,
      subject: { id: "p1", name: "Project", entity_type: "project", is_self: false }, kind: "authority",
      group_status: "conflicted", row_version: this.rowVersion, opened_at: "2026-12-09T11:00:00Z",
    };
    const resolution = { id: "r1", group_id: CARD, choice: "choose", chosen_version_id: NOTES,
      correction_version_id: "cv1", note: null, created_at: "2026-12-13T09:00:00Z" };
    if (this.stage === "resolved") {
      const mine = version("cv1", "PKR 1.5 M", true, {
        created_by: "user", source_authority: "user_correction", selection_reason_code: "USER_CORRECTION",
        evidence_time: "2026-12-13T09:00:00Z", sources: [] });
      return { ...common, id: CARD, status: "resolved", needs_review: false, opened_reason: "HIGHER_AUTHORITY",
        resolution: "user_correction", resolved_reason: "USER_CORRECTION", resolved_at: "2026-12-13T09:00:00Z",
        current_version_id: "cv1", current_reason_code: "USER_CORRECTION", versions: [mine, sow(false), notes],
        can_keep: true, choosable_version_ids: [SOW, NOTES], history: [], resolutions: [resolution],
        undo_correction_id: CORRECTION, undo_until: "2999-01-01T00:00:00Z" };
    }
    const reopened = this.stage === "reopened";
    return { ...common, id: reopened ? REOPENED : CARD, status: "open", needs_review: true,
      opened_reason: reopened ? "CORRECTION_UNDONE" : "HIGHER_AUTHORITY", resolution: null, resolved_reason: null,
      resolved_at: null, current_version_id: SOW, current_reason_code: "HIGHER_AUTHORITY", versions: [sow(true), notes],
      can_keep: true, choosable_version_ids: [NOTES],
      history: reopened ? [{ id: CARD, kind: "authority", status: "resolved", opened_reason: "HIGHER_AUTHORITY",
        opened_at: "2026-12-09T11:00:00Z", resolution: "user_correction", resolved_reason: "USER_CORRECTION",
        resolved_at: "2026-12-13T09:00:00Z" }] : [],
      resolutions: reopened ? [resolution] : [], undo_correction_id: null, undo_until: null };
  }
}

async function mockApp(page: Page, board: Board) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME_USER);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/notifications") return json(route, 200, { items: [], unread: 0 });
    if (path === "/api/v1/conflicts" && method === "GET") {
      const card = board.card();
      return json(route, 200, { cards: [card], open_count: card.status === "open" ? 1 : 0, resolved_count: card.status === "open" ? 0 : 1 });
    }
    if (path === `/api/v1/conflicts/${CARD}/resolve` && method === "POST") {
      const ifMatch = request.headers()["if-match"];
      board.writes.push({ path, body: request.postDataJSON(), ifMatch });
      if (ifMatch !== `"${board.rowVersion}"`) return json(route, 412, { status: 412, code: "precondition_failed" });
      board.stage = "resolved";
      board.rowVersion += 1;
      return json(route, 200, board.card());
    }
    if (path === `/api/v1/memory/corrections/${CORRECTION}/undo` && method === "POST") {
      board.writes.push({ path, body: null, ifMatch: undefined });
      board.stage = "reopened";
      board.rowVersion += 1;
      return json(route, 200, {});
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

test("a choice becomes the user's correction, keeps the history and can be undone", async ({ page }) => {
  const board = new Board();
  await mockApp(page, board);
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Conflicts" }).click();
  await expect(page).toHaveURL(/\/conflicts$/);
  await expect(page.getByRole("heading", { level: 1, name: "Conflicts · 1 open" })).toBeVisible();

  const card = page.getByRole("list", { name: "Open conflicts" }).getByRole("article");
  await expect(card.getByText(/^Current: PKR 1\.2 M · Signed SOW v2 · an official document/)).toBeVisible();
  await expect(card.getByText(/^Other: PKR 1\.5 M · Review meeting notes \(2 copies of one source\) · notes by people involved/)).toBeVisible();
  await expect(card.getByText(/We agreed the budget is PKR 1\.5 M/)).toBeVisible();
  await expect(card.getByText(/^Why this one is current: [^(]*$/)).toBeVisible();
  await expectAccessible(page);

  await card.getByRole("button", { name: "Choose PKR 1.5 M" }).click();
  await expect(page.getByRole("status")).toHaveText(/^Saved as your correction: .* is PKR 1\.5 M\. You can undo it for 10 minutes\.$/);
  await expect(page.getByRole("heading", { level: 1, name: "Conflicts · 0 open" })).toBeVisible();
  await expect(page.getByText("No open conflicts.")).toBeVisible();

  await page.getByText("Resolved (1)").click();
  const resolved = page.getByRole("list", { name: "Resolved conflicts" }).getByRole("article");
  await expect(resolved.getByText(/^Current: PKR 1\.5 M · You · your correction/)).toBeVisible();
  await expect(resolved.getByText(/^Other: PKR 1\.2 M · Signed SOW v2/)).toBeVisible();
  await expect(resolved.getByText("You chose another value")).toBeVisible();
  await expectAccessible(page);

  await resolved.getByRole("button", { name: "Undo my correction" }).click();
  await expect(page.getByRole("status")).toHaveText(/is back to what it was\.$/);
  const again = page.getByRole("list", { name: "Open conflicts" }).getByRole("article");
  await expect(again.getByText("You chose another value · 1 earlier episode kept")).toBeVisible();

  expect(board.writes).toEqual([
    { path: `/api/v1/conflicts/${CARD}/resolve`, body: { choice: "choose", version_id: NOTES }, ifMatch: '"3"' },
    { path: `/api/v1/memory/corrections/${CORRECTION}/undo`, body: null, ifMatch: undefined },
  ]);
});

test("Both are wrong asks for the right value, by keyboard and on a phone-sized screen", async ({ page }) => {
  const board = new Board();
  await mockApp(page, board);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/conflicts");
  const card = page.getByRole("list", { name: "Open conflicts" }).getByRole("article");
  await card.getByRole("button", { name: "Both are wrong…" }).click();
  await card.getByLabel("Right value").fill("PKR 1.3 M");
  await card.getByLabel(/Note or where it comes from/).fill("Finance email of 12 Dec");
  await expectAccessible(page);
  await card.getByLabel(/Note or where it comes from/).press("Enter");
  await expect(page.getByRole("status")).toContainText("Saved as your correction");
  expect(board.writes[0]).toEqual({
    path: `/api/v1/conflicts/${CARD}/resolve`,
    body: { choice: "both_wrong", value: "PKR 1.3 M", note: "Finance email of 12 Dec" },
    ifMatch: '"3"',
  });
});
