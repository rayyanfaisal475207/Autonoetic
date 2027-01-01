import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/** Documents and Calendar screens against a small stateful API mock. */

const ME = { id: "u1", email: "a@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];
const DOC_ID = "01a20f95-16ab-76b2-9180-bb2be96a17e1";

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

function version(status: string) {
  return {
    id: "v1",
    version_no: 1,
    parse_status: status,
    error_code: null,
    page_count: status === "parsed" ? 3 : null,
    searchable: status === "parsed",
    mime: "text/plain",
    original_filename: "notes.txt",
    size_bytes: 120,
    created_at: "2026-11-25T08:00:00Z",
  };
}

test("documents: upload, follow processing, delete and see it verified", async ({ page }) => {
  const state = { docs: [] as { id: string; title: string; status: string }[], deleted: false, deletionPolls: 0 };
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/documents" && method === "GET") {
      return json(route, 200, state.docs.map((d) => ({ id: d.id, title: d.title, status: "active", current_version: version(d.status) })));
    }
    if (path === "/api/v1/documents" && method === "POST") {
      expect(request.headers()["content-type"]).toContain("multipart/form-data");
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      state.docs = [{ id: DOC_ID, title: "notes.txt", status: "queued" }];
      return json(route, 201, { item_id: DOC_ID, version_id: "v1", version_no: 1, sha256: "a", size_bytes: 120, mime: "text/plain", page_count: null, parse_status: "queued", reupload_after_delete: false });
    }
    if (path === `/api/v1/documents/${DOC_ID}/events`) {
      const doc = state.docs[0];
      if (doc) doc.status = "parsed";
      const frame = (stage: string, pct: number) =>
        `event: job.progress\ndata: ${JSON.stringify({ event: "job.progress", document_id: DOC_ID, stage, pct })}\n\n`;
      return route.fulfill({ status: 200, contentType: "text/event-stream", body: frame("parsing", 50) + frame("parsed", 100) });
    }
    if (path === `/api/v1/documents/${DOC_ID}` && method === "DELETE") {
      state.docs = [];
      state.deleted = true;
      return json(route, 202, { deletion_request_id: "d1", status: "pending" });
    }
    if (path === "/api/v1/deletions") {
      if (!state.deleted) return json(route, 200, []);
      state.deletionPolls += 1;
      const done = state.deletionPolls > 1;
      return json(route, 200, [{
        id: "d1", scope: "item", target: DOC_ID, status: done ? "completed" : "pending",
        requested_at: "2026-11-25T09:00:00Z", verified_at: done ? "2026-11-25T09:00:02Z" : null,
        residue: done ? { postgres: 0, chroma: 0, object: 0 } : {},
        tasks: done ? ["chroma", "object", "postgres"].map((store) => ({ store, status: "done", removed: 1, attempts: 1, verified: true })) : [],
      }]);
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });

  await page.goto("/documents");
  await expect(page.getByText(/No documents yet/)).toBeVisible();
  await expectAccessible(page);
  await page.getByLabel("Upload documents").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Week 1: data structures.") });
  await expect(page.getByText("Uploaded “notes.txt”. Reading it now.")).toBeVisible();
  const row = page.getByRole("listitem").filter({ hasText: "notes.txt" }).first();
  await expect(row.getByText("Ready")).toBeVisible();
  await expect(row.getByText(/3 pages/)).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("button", { name: "Delete notes.txt" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("can't undo this");
  await expectAccessible(page);
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("Deleted and verified")).toBeVisible({ timeout: 8000 });
  await expect(page.getByText(/chroma ✓ · object ✓ · postgres ✓/)).toBeVisible();
});

test("documents: upload a batch of 100 files and see a status for each", async ({ page }) => {
  const batches: number[] = [];
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/documents" && request.method() === "GET") return json(route, 200, []);
    if (path === "/api/v1/deletions") return json(route, 200, []);
    if (path === "/api/v1/documents/batch" && request.method() === "POST") {
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      const names = [...(request.postData() ?? "").matchAll(/filename="([^"]+)"/g)].map((m) => m[1]!);
      batches.push(names.length);
      const items = names.map((filename, index) => filename === "week-50.txt"
        ? { index, filename, status: "rejected", document: null, error: { status: 422, code: "unsupported_type", detail: "This file is not a PDF, DOCX or TXT file." } }
        : { index, filename, status: "created", error: null, document: { item_id: `d-${filename}`, version_id: "v1", version_no: 1, sha256: filename,
            size_bytes: 10, mime: "text/plain", page_count: null, parse_status: "queued", reupload_after_delete: false, duplicate_of: null } });
      return json(route, 200, { items, created: items.filter((i) => i.status === "created").length, duplicates: 0,
        rejected: items.filter((i) => i.status === "rejected").length });
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });

  await page.goto("/documents");
  await expect(page.getByText(/No documents yet/)).toBeVisible();
  const files = Array.from({ length: 100 }, (_, i) => ({ name: `week-${i + 1}.txt`, mimeType: "text/plain", buffer: Buffer.from(`Week ${i + 1}`) }));
  await page.getByLabel("Upload documents").setInputFiles(files);
  await expect(page.getByText("Uploaded 99 of 100 files. 1 refused.")).toBeVisible();
  expect(batches).toEqual(Array(10).fill(10));
  const list = page.getByRole("list", { name: "Files in this upload" });
  await expect(list.getByRole("listitem")).toHaveCount(100);
  await expect(list.getByRole("listitem").filter({ hasText: "week-50.txt" })).toContainText("This file is not a PDF, DOCX or TXT file.");
  await expectAccessible(page);
});

test("calendar: return from Google, choose calendars and see the week", async ({ page }) => {
  const now = new Date();
  now.setHours(10, 0, 0, 0);
  const state = { selected: ["student@example.edu"] as string[] };
  const connection = () => ({
    id: "acc1", provider: "google", display_email: "student@example.edu", status: "connected", oauth_mode: "testing",
    reauth_by: "2026-12-02T08:00:00Z", scopes: [],
    selection_consent: { version: "1.0", text: "Autonoetic may read the events of this calendar." },
    calendars: [
      ["student@example.edu", "student@example.edu", true],
      ["fyp", "FYP group", false],
      ["family", "Family", false],
    ].map(([id, name, primary]) => ({
      calendar_id: id, display_name: name, primary, access_role: "owner", time_zone: "Asia/Karachi",
      selected: state.selected.includes(id as string), source_id: state.selected.includes(id as string) ? `s-${id}` : null,
      sync: state.selected.includes(id as string)
        ? { state: "up_to_date", error_code: null, last_success_at: new Date().toISOString(), last_attempt_at: null, next_sync_at: new Date(Date.now() + 900_000).toISOString(), events: 2 }
        : null,
    })),
  });
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/connections") return json(route, 200, [connection()]);
    if (path === "/api/v1/connections/acc1/calendars") {
      state.selected = (request.postDataJSON() as { calendar_ids: string[] }).calendar_ids;
      return json(route, 200, connection());
    }
    if (path === "/api/v1/calendar/events") {
      return json(route, 200, [{
        id: "e1", source_id: "s1", calendar: "student@example.edu", title: "FYP supervisor meeting", location: "Room 2.14",
        status: "confirmed", all_day: false, start_at: now.toISOString(), end_at: new Date(now.getTime() + 2700_000).toISOString(),
        start_date: null, end_date: null, time_zone: "Asia/Karachi", recurrence: [], recurring_event_id: null,
        original_start_at: null, original_start_date: null,
      }]);
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });

  await page.goto("/calendar?account_id=acc1");
  await expect(page.getByText("Google Calendar is connected. Choose which calendars Autonoetic may read.")).toBeVisible();
  await expect(page.getByText("Up to date")).toBeVisible();
  await expect(page.getByText("FYP supervisor meeting")).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("checkbox", { name: /FYP group/ }).check();
  await page.getByRole("button", { name: "Save choice" }).click();
  await expect(page.getByText("Saved. Newly selected calendars sync now.")).toBeVisible();
  expect(state.selected).toEqual(["student@example.edu", "fyp"]);
  await expect(page.getByRole("checkbox", { name: /Family/ })).not.toBeChecked();

  await page.getByRole("button", { name: "Disconnect" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("Stop collection");
  await expectAccessible(page);
});
