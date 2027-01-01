import { expect, test, type Locator, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/**
 * Keyboard-only flows (SRS QUAL-09, MC2): sign-in, upload, chat and the evidence inspector,
 * driven with Tab, Shift+Tab, Enter, Space and Escape only. Every stop Tab lands on must be
 * visible, so a hidden control in the tab order fails (WCAG 2.4.7, 2.4.11).
 */

const ME = { id: "u1", email: "a@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];
const REF = "0c1d1e1f-0000-4000-8000-000000000001";
const DOC_ID = "01a20f95-16ab-76b2-9180-bb2be96a17e1";
const PASSWORD = "correct horse battery staple";

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

const sse = (frames: object[]) =>
  frames.map((f) => `event: ${(f as { event: string }).event}\ndata: ${JSON.stringify(f)}\n\n`).join("");

type Handler = (route: Route, path: string, method: string) => Promise<boolean>;

async function mockApi(page: Page, state: { signedIn: boolean }, extra: Handler = async () => false) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") {
      return state.signedIn ? json(route, 200, ME) : json(route, 401, { status: 401, code: "unauthenticated" });
    }
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/auth/login" && method === "POST") {
      const body = request.postDataJSON() as { password?: string };
      if (body.password !== PASSWORD) return json(route, 401, { status: 401, code: "unauthenticated" });
      state.signedIn = true;
      return json(route, 204);
    }
    if (await extra(route, path, method)) return;
    if (method === "GET") return json(route, 200, []);
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

/** What has focus, and whether a sighted keyboard user can see it. */
async function focused(page: Page): Promise<{ label: string; visible: boolean }> {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) return { label: "body", visible: true };
    const box = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    const label =
      el.getAttribute("aria-label") || el.textContent?.trim().slice(0, 40) || el.getAttribute("name") || el.id || el.tagName;
    return {
      label: `${el.tagName.toLowerCase()} "${label}"`,
      visible: box.width > 2 && box.height > 2 && style.visibility !== "hidden" && style.opacity !== "0",
    };
  });
}

/** Press Tab (or Shift+Tab) until `target` has focus; every stop on the way must be visible. */
async function tabTo(page: Page, target: Locator, { back = false, max = 40 } = {}) {
  const hidden: string[] = [];
  if (await target.evaluate((el) => el === document.activeElement)) return;
  for (let i = 0; i < max; i += 1) {
    await page.keyboard.press(back ? "Shift+Tab" : "Tab");
    const stop = await focused(page);
    if (!stop.visible) hidden.push(stop.label);
    if (await target.evaluate((el) => el === document.activeElement)) {
      expect(hidden, "every Tab stop is visible").toEqual([]);
      return;
    }
  }
  throw new Error(`Tab never reached the target within ${max} presses`);
}

test("sign-in works with the keyboard alone", async ({ page }) => {
  const state = { signedIn: false };
  await mockApi(page, state);
  await page.goto("/sign-in");
  await tabTo(page, page.getByLabel("Email"));
  await page.keyboard.type("a@example.edu");
  await tabTo(page, page.getByLabel("Password"));
  await page.keyboard.type("wrong password");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "Email or password is wrong." })).toBeVisible();

  // back to the password from wherever the error left focus, then retype and submit
  await tabTo(page, page.getByLabel("Password"), { back: true });
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type(PASSWORD);
  await page.keyboard.press("Enter");
  await expect(page).not.toHaveURL(/sign-in/);
  expect(state.signedIn).toBe(true);
});

test("a document is uploaded and deleted with the keyboard alone", async ({ page }) => {
  const docs: { id: string; title: string }[] = [];
  await mockApi(page, { signedIn: true }, async (route, path, method) => {
    if (path === "/api/v1/documents" && method === "GET") {
      await json(route, 200, docs.map((d) => ({ id: d.id, title: d.title, status: "active", current_version: {
        id: "v1", version_no: 1, parse_status: "parsed", error_code: null, page_count: 1, searchable: true, mime: "text/plain",
        original_filename: d.title, size_bytes: 24, created_at: "2026-11-25T08:00:00Z" } })));
      return true;
    }
    if (path === "/api/v1/documents" && method === "POST") {
      docs.push({ id: DOC_ID, title: "notes.txt" });
      await json(route, 201, { item_id: DOC_ID, version_id: "v1", version_no: 1, sha256: "a", size_bytes: 24, mime: "text/plain",
        page_count: 1, parse_status: "parsed", reupload_after_delete: false });
      return true;
    }
    if (path === `/api/v1/documents/${DOC_ID}/events`) {
      await route.fulfill({ status: 200, contentType: "text/event-stream", body: sse([
        { event: "job.progress", document_id: DOC_ID, stage: "parsed", pct: 100 }]) });
      return true;
    }
    if (path === `/api/v1/documents/${DOC_ID}` && method === "DELETE") {
      docs.length = 0;
      await json(route, 202, { deletion_request_id: "d1", status: "pending" });
      return true;
    }
    return false;
  });

  await page.goto("/documents");
  await expect(page.getByText(/No documents yet/)).toBeVisible();
  const choose = page.getByRole("button", { name: "Choose files" });
  await tabTo(page, choose);
  const chooser = page.waitForEvent("filechooser");
  await page.keyboard.press("Enter");
  await (await chooser).setFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Week 1: data structures.") });
  await expect(page.getByText("Uploaded “notes.txt”. Reading it now.")).toBeVisible();

  await tabTo(page, page.getByRole("button", { name: "Delete notes.txt" }));
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toBeVisible();
  // focus moves into the confirmation and stays there
  await expect.poll(() => dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true);
  for (let i = 0; i < 4; i += 1) {
    await page.keyboard.press("Tab");
    expect(await dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true);
  }
  await tabTo(page, dialog.getByRole("button", { name: "Delete" }));
  await page.keyboard.press("Enter");
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("listitem").filter({ hasText: "notes.txt" })).toHaveCount(0);
});

test("chat and the evidence inspector work with the keyboard alone", async ({ page }) => {
  const messages: object[] = [];
  const msg = (id: string, role: "user" | "assistant", extra: object = {}) => ({
    id, role, content: "", condition: role === "assistant" ? "C" : null, status: role === "assistant" ? "answered" : null,
    grounding: role === "assistant" ? "pass" : null, reason_code: null, created_at: "2026-11-27T08:00:00Z", claims: [],
    citations: [], trace: null, ...extra });
  await mockApi(page, { signedIn: true }, async (route, path, method) => {
    if (path === "/api/v1/chat/sessions" && method === "GET") {
      await json(route, 200, [{ id: "s1", title: "Midterm", created_at: "2026-11-27T08:00:00Z" }]);
      return true;
    }
    if (path === "/api/v1/chat/sessions/s1/messages" && method === "GET") {
      await json(route, 200, messages);
      return true;
    }
    if (path === "/api/v1/chat/sessions/s1/messages" && method === "POST") {
      const content = (route.request().postDataJSON() as { content: string }).content;
      messages.push(msg("q1", "user", { content }), msg("a1", "assistant", {
        content: "The midterm is on Saturday 14 March 2026 at 09:00.", claims: ["The midterm is on Saturday 14 March 2026 at 09:00."],
        citations: [{ claim_index: 0, evidence_kind: "chunk", evidence_ref: REF, source_item_id: "d1" }] }));
      await route.fulfill({ status: 200, contentType: "text/event-stream", body: sse([
        { event: "run.started", run_id: "r1", workflow: "cross_source_qa" },
        { event: "answer.delta", text: "The midterm is on Saturday 14 March 2026 at 09:00. " },
        { event: "answer.citation", claim_index: 0, evidence_id: REF },
        { event: "answer.completed", message_id: "a1", grounding: "pass" },
      ]) });
      return true;
    }
    if (path === `/api/v1/evidence/chunk/${REF}`) {
      const text = "CS-401 Machine Learning\n\nThe midterm exam is on Saturday 14 March 2026, 09:00 in Hall B.";
      await json(route, 200, { kind: "chunk", ref: REF, spans: [{ document_id: "d1", title: "CS-401 syllabus", version_no: 2,
        is_current_version: true, added_at: "2026-01-06T05:00:00Z", page: 3, text, highlight_start: text.indexOf("The midterm"),
        highlight_end: text.length }] });
      return true;
    }
    if (path === "/api/v1/feedback" && method === "POST") {
      await json(route, 200, { id: "fb", target_type: "citation", target_id: "a1", feedback_type: "relevant", handler_status: "applied",
        result: {}, replayed: false });
      return true;
    }
    return false;
  });

  await page.goto("/chat");
  await tabTo(page, page.getByLabel("Your question"));
  await page.keyboard.type("When is the CS-401 midterm?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("The midterm is on Saturday 14 March 2026 at 09:00.")).toBeVisible();

  const chip = page.getByRole("button", { name: "Citation 1: open the evidence" });
  await tabTo(page, chip, { back: true });
  await page.keyboard.press("Enter");
  const drawer = page.getByRole("dialog", { name: "Evidence · Citation 1" });
  await expect(drawer.locator("mark")).toBeVisible();
  // focus is inside the inspector and Tab stays there
  await expect.poll(() => drawer.evaluate((d) => d.contains(document.activeElement))).toBe(true);
  for (let i = 0; i < 6; i += 1) {
    await page.keyboard.press("Tab");
    expect(await drawer.evaluate((d) => d.contains(document.activeElement))).toBe(true);
  }
  await tabTo(page, drawer.getByRole("button", { name: "Yes" }));
  await page.keyboard.press("Space");
  await expect(drawer.getByText("Thanks, noted: relevant.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  // focus returns to the chip that opened it
  await expect(chip).toBeFocused();
});
