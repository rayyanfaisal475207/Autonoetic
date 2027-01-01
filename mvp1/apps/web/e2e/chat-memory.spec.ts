import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/** Chat, evidence inspector and Memory screens against a small stateful API mock (MVP1 8). */

const ME = { id: "u1", email: "a@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];
const REF = "0c1d1e1f-0000-4000-8000-000000000001";
const FACT_ID = "f0000000-0000-4000-8000-000000000001";

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

const sse = (frames: object[]) =>
  frames.map((f) => `event: ${(f as { event: string }).event}\ndata: ${JSON.stringify(f)}\n\n`).join("");

function message(id: string, role: "user" | "assistant", extra: object = {}) {
  return { id, role, content: "", condition: role === "assistant" ? "C" : null, status: role === "assistant" ? "answered" : null,
    grounding: role === "assistant" ? "pass" : null, reason_code: null, created_at: "2026-11-27T08:00:00Z", claims: [], citations: [],
    trace: null, ...extra };
}

function factBody(rowVersion: number, corrected = false) {
  const versions: Record<string, unknown>[] = [
    { id: "v1", value_display: "Saturday 14 March 2026, 09:00", value: null, claim_status: corrected ? "superseded" : "current",
      claim_stability: "time_sensitive", verification: "unverified", confidence: 0.9, source_authority: "authoritative_issuer",
      selection_reason_code: corrected ? "USER_CORRECTION" : "FIRST_EVIDENCE", selection_reason_detail: null, created_by: "system",
      evidence_time: "2026-01-06T05:00:00Z", valid_until: "2099-03-14T04:00:00Z", stale_after: null,
      evidence: [{ evidence_id: "ev1", document_id: "d1", document_title: "CS-401 syllabus", version_no: 1, quote: "Midterm: 14 March", role: "supports" }] },
  ];
  if (corrected) {
    versions.push({ ...versions[0]!, id: "v2", value_display: "Saturday 28 March 2026, 10:00", claim_status: "current",
      verification: "user_confirmed", source_authority: "user_correction", selection_reason_code: "USER_CORRECTION",
      selection_reason_detail: "moved by email", created_by: "user", evidence: [] });
  }
  return { id: FACT_ID, subject: { id: "e1", name: "CS-401", entity_type: "project", is_self: false }, predicate: "event_time",
    qualifier: "midterm", group_status: "resolved", row_version: rowVersion, versions };
}

async function mockApp(page: Page, extra: (route: Route, path: string, method: string) => Promise<boolean>) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (await extra(route, path, method)) return;
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

test("chat: streams a cited answer, opens the evidence at its span, and records feedback", async ({ page }) => {
  const state = { messages: [] as object[], feedback: [] as object[], evidenceGone: false };
  await mockApp(page, async (route, path, method) => {
    if (path === "/api/v1/chat/sessions" && method === "GET") return json(route, 200, [{ id: "s1", title: "Midterm", created_at: "2026-11-27T08:00:00Z" }]).then(() => true);
    if (path === "/api/v1/chat/sessions/s1/messages" && method === "GET") return json(route, 200, state.messages).then(() => true);
    if (path === "/api/v1/chat/sessions/s1/messages" && method === "POST") {
      expect(route.request().headers()["idempotency-key"]).toBeTruthy();
      const content = (route.request().postDataJSON() as { content: string }).content;
      if (content.includes("poster")) {
        state.messages.push(message("q2", "user", { content }), message("a2", "assistant", { status: "abstained", grounding: "not_checked", reason_code: "no_relevant_evidence" }));
        await route.fulfill({ status: 200, contentType: "text/event-stream", body: sse([
          { event: "run.started", run_id: "r2", workflow: "cross_source_qa" },
          { event: "run.status", stage: "retrieving" },
          { event: "answer.abstained", reason_code: "no_relevant_evidence", missing_slots: [] },
        ]) });
        return true;
      }
      state.messages.push(message("q1", "user", { content }), message("a1", "assistant", {
        content: "The midterm is on Saturday 14 March 2026 at 09:00.", claims: ["The midterm is on Saturday 14 March 2026 at 09:00."],
        citations: [{ claim_index: 0, evidence_kind: "chunk", evidence_ref: REF, source_item_id: "d1" }] }));
      await route.fulfill({ status: 200, contentType: "text/event-stream", body: sse([
        { event: "run.started", run_id: "r1", workflow: "cross_source_qa" },
        { event: "run.status", stage: "retrieving" },
        { event: "run.status", stage: "verifying" },
        { event: "answer.delta", text: "The midterm is on Saturday 14 March 2026 at 09:00. " },
        { event: "answer.citation", claim_index: 0, evidence_id: REF },
        { event: "answer.completed", message_id: "a1", grounding: "pass" },
      ]) });
      return true;
    }
    if (path === `/api/v1/evidence/chunk/${REF}`) {
      if (state.evidenceGone) return json(route, 404, { status: 404, code: "not_found", detail: "This evidence is no longer available." }).then(() => true);
      const text = "CS-401 Machine Learning\n\nThe midterm exam is on Saturday 14 March 2026, 09:00 in Hall B.";
      const start = text.indexOf("The midterm");
      return json(route, 200, { kind: "chunk", ref: REF, spans: [{ document_id: "d1", title: "CS-401 syllabus", version_no: 2,
        is_current_version: true, added_at: "2026-01-06T05:00:00Z", page: 3, text, highlight_start: start, highlight_end: text.length }] }).then(() => true);
    }
    if (path === "/api/v1/feedback" && method === "POST") {
      state.feedback.push(route.request().postDataJSON() as object);
      return json(route, 200, { id: "fb", target_type: "message", target_id: "a1", feedback_type: "relevant", handler_status: "applied", result: {}, replayed: false }).then(() => true);
    }
    return false;
  });

  await page.goto("/chat");
  await expect(page.getByRole("heading", { name: "Chat" })).toBeVisible();
  await expectAccessible(page);
  await page.getByLabel("Your question").fill("When is the CS-401 midterm?");
  await page.getByRole("button", { name: "Send" }).click();
  const chip = page.getByRole("button", { name: "Citation 1: open the evidence" });
  await expect(chip).toBeVisible();
  await expect(page.getByText("The midterm is on Saturday 14 March 2026 at 09:00.")).toBeVisible();
  await expectAccessible(page);

  await chip.click();
  const drawer = page.getByRole("dialog", { name: "Evidence · Citation 1" });
  await expect(drawer).toBeVisible();
  await expect(drawer.locator("mark")).toHaveText("The midterm exam is on Saturday 14 March 2026, 09:00 in Hall B.");
  await expect(drawer.getByText("Current version")).toBeVisible();
  await expectAccessible(page);
  await drawer.getByRole("button", { name: "Yes" }).click();
  await expect(drawer.getByText("Thanks, noted: relevant.")).toBeVisible();
  expect(state.feedback.at(-1)).toEqual({ target_type: "citation", target_id: "a1", citation_ref: REF, feedback_type: "relevant" });
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();

  state.evidenceGone = true;
  await chip.click();
  await expect(page.getByText("This evidence is no longer available.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Close evidence" }).click();

  await page.getByLabel("Your question").fill("What did the supervisor say about the poster?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("I couldn't find this in your documents or calendar.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Upload a document" })).toBeVisible();
  await expectAccessible(page);
});

test("chat: rename a conversation, regenerate its answer, then delete it after confirming", async ({ page }) => {
  const answerText = "The midterm is on Saturday 14 March 2026 at 09:00.";
  const state = {
    sessions: [{ id: "s1", title: "Midterm", created_at: "2026-11-27T08:00:00Z" }],
    messages: [
      message("q1", "user", { content: "When is the CS-401 midterm?" }),
      message("a1", "assistant", { content: answerText, claims: [answerText] }),
    ] as object[],
    deleted: 0,
  };
  await mockApp(page, async (route, path, method) => {
    if (path === "/api/v1/chat/sessions" && method === "GET") return json(route, 200, state.sessions).then(() => true);
    if (path === "/api/v1/chat/sessions/s1" && method === "PATCH") {
      expect(route.request().headers()["idempotency-key"]).toBeTruthy();
      state.sessions[0]!.title = (route.request().postDataJSON() as { title: string }).title;
      return json(route, 200, state.sessions[0]).then(() => true);
    }
    if (path === "/api/v1/chat/sessions/s1" && method === "DELETE") {
      state.deleted += 1;
      state.sessions = [];
      state.messages = [];
      return json(route, 204).then(() => true);
    }
    if (path === "/api/v1/chat/sessions/s1/messages" && method === "GET") return json(route, 200, state.messages).then(() => true);
    if (path === "/api/v1/chat/messages/a1/regenerate" && method === "POST") {
      state.messages.push(message("a2", "assistant", { content: answerText, claims: [answerText], regenerated_from: "a1" }));
      await route.fulfill({ status: 200, contentType: "text/event-stream", body: sse([
        { event: "run.started", run_id: "r2", workflow: "cross_source_qa" },
        { event: "run.status", stage: "retrieving" },
        { event: "answer.delta", text: `${answerText} ` },
        { event: "answer.completed", message_id: "a2", grounding: "pass" },
      ]) });
      return true;
    }
    return false;
  });

  await page.goto("/chat");
  await expect(page.getByRole("heading", { name: "Midterm" })).toBeVisible();
  await page.getByRole("button", { name: "Rename" }).click();
  await page.getByLabel("Conversation name").fill("CS-401 exams");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "CS-401 exams" })).toBeVisible();

  await page.getByRole("button", { name: "Regenerate" }).click();
  await expect(page.getByText("Regenerated answer")).toBeVisible();
  await expect(page.getByText(answerText)).toHaveCount(2);
  await expect(page.getByText("When is the CS-401 midterm?")).toHaveCount(1);
  await expectAccessible(page);

  await page.getByRole("button", { name: "Delete" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("can't undo this");
  await expectAccessible(page);
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText(/No questions yet/)).toBeVisible();
  expect(state.deleted).toBe(1);
});

test("memory: list, detail, correct with the version read, and delete after confirmation", async ({ page }) => {
  const state = { corrected: false, deleted: false, posts: [] as Record<string, unknown>[] };
  await mockApp(page, async (route, path, method) => {
    if (path === "/api/v1/memory/facts") return json(route, 200, state.deleted ? [] : [factBody(state.corrected ? 4 : 3, state.corrected)]).then(() => true);
    if (path === `/api/v1/memory/facts/${FACT_ID}`) {
      if (state.deleted) return json(route, 404, { status: 404, code: "not_found" }).then(() => true);
      return json(route, 200, factBody(state.corrected ? 4 : 3, state.corrected)).then(() => true);
    }
    if (path === "/api/v1/memory/confirmations") return json(route, 200, []).then(() => true);
    if (path === "/api/v1/memory/commitments") return json(route, 200, [{ id: "c1", description: "Share the lab notes", owner: { id: "e2", name: "Bilal", entity_type: "person", is_self: false },
      due_at: null, due_date: "2026-03-13", status: "open", confirmation: "proposed", confidence: 0.8, evidence: [] }]).then(() => true);
    if (path === "/api/v1/feedback" && method === "POST") {
      const body = route.request().postDataJSON() as Record<string, unknown>;
      expect(route.request().headers()["idempotency-key"]).toBeTruthy();
      state.posts.push(body);
      if (body.feedback_type === "correct") state.corrected = true;
      if (body.feedback_type === "delete") state.deleted = true;
      return json(route, 200, { id: "fb", target_type: "fact", target_id: FACT_ID, feedback_type: body.feedback_type, handler_status: "applied", result: {}, replayed: false }).then(() => true);
    }
    return false;
  });

  await page.goto("/memory");
  await expect(page.getByRole("heading", { name: "Memory" })).toBeVisible();
  await expect(page.getByText("Stated in an official document")).toBeVisible();
  await expect(page.getByText("Share the lab notes")).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("link", { name: "CS-401 midterm · time" }).click();
  await expect(page.getByRole("heading", { name: "CS-401 midterm · time" })).toBeVisible();
  await expectAccessible(page);
  await page.getByLabel("Correct value").fill("Saturday 28 March 2026, 10:00");
  await page.getByLabel("Note (optional)").fill("moved by email");
  await page.getByRole("button", { name: "Save correction" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved" })).toBeVisible();
  await expect(page.getByText("Your correction").first()).toBeVisible();
  expect(state.posts[0]).toMatchObject({ feedback_type: "correct", expected_row_version: 3, value: "Saturday 28 March 2026, 10:00" });

  await page.getByRole("button", { name: "Delete this fact" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("won't learn it again");
  await expectAccessible(page);
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(page).toHaveURL(/\/memory$/);
  await expect(page.getByText(/Facts appear here after your documents are read/)).toBeVisible();
});

test("memory and chat error states are announced and accessible", async ({ page }) => {
  await mockApp(page, async (route, path) => {
    if (path === "/api/v1/memory/facts" || path === "/api/v1/chat/sessions") {
      return json(route, 500, { status: 500, code: "internal_error" }).then(() => true);
    }
    if (["/api/v1/memory/confirmations", "/api/v1/memory/commitments", "/api/v1/memory/items"].includes(path)) {
      return json(route, 200, []).then(() => true);
    }
    return false;
  });
  await page.goto("/memory");
  await expect(page.getByRole("alert").filter({ hasText: "Facts couldn't load" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
  await expectAccessible(page);
  await page.goto("/chat");
  await expect(page.getByRole("alert").filter({ hasText: "Conversations couldn't load" })).toBeVisible();
  await expectAccessible(page);
});
