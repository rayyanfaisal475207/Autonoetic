import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/** Connections: Google Drive (MVP2 4), Gmail (MVP2 5) and Google Tasks (MVP3 M3-02) against a small
 * stateful API mock and a Picker stand-in. */

const ME = { id: "u1", email: "a@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];
// Another origin, as the mock providers' Picker stub is (tools/mock-providers, F11).
const PICKER = "http://127.0.0.1:3199/picker";

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

const sync = (state: string, error_code: string | null = null) => ({
  state,
  error_code,
  last_success_at: state === "up_to_date" ? new Date().toISOString() : null,
  last_attempt_at: null,
  next_sync_at: state === "up_to_date" ? new Date(Date.now() + 900_000).toISOString() : null,
  events: 0,
});

function driveFile(id: string, name: string, extra: Record<string, unknown> = {}) {
  return {
    source_id: `s-${id}`, file_id: id, name, mime_type: "application/vnd.google-apps.document", status: "fetched", reason: null,
    trashed: false, deleted_at_provider: false, authority_tag: "normal", selected: true, retained_data: "usable", versions: 1,
    sync: sync("up_to_date"), ...extra,
  };
}

const GMAIL_CONSENT = "Autonoetic reads only the Gmail messages that carry a label you select here.";
const TASKS_CONSENT = "Autonoetic may read the tasks in the Google Tasks lists you select here.";

function tasksPart(extra: Record<string, unknown> = {}) {
  return { granted: false, consent: { version: "1.0", text: TASKS_CONSENT }, lists: [], ...extra };
}

function contactsPart(extra: Record<string, unknown> = {}) {
  return {
    granted: false, consent: { version: "1.0", text: "c" }, collecting: false, source_id: null, retained_data: null,
    contacts: 0, people: 0, sync: null, ...extra,
  };
}

function gmailPart(extra: Record<string, unknown> = {}) {
  return {
    granted: false, consent: { version: "1.0", text: GMAIL_CONSENT }, labels: [], source_id: null, collecting: false,
    retained_data: null, attachments_enabled: false, messages: 0, excluded: 0, capped: false, sync: null, ...extra,
  };
}

test("connections: pick Drive files in the Picker, see their status and disconnect", async ({ page, context }) => {
  const state = {
    files: [
      driveFile("big01", "Thesis data", { mime_type: "application/vnd.google-apps.spreadsheet", status: "too_large", reason: "export_over_10mb", versions: 0 }),
      driveFile("gone01", "Old notes", { sync: sync("error", "permission_lost") }),
    ] as Record<string, unknown>[],
    picked: [] as unknown[],
    disconnect: null as unknown,
  };
  const connection = () => ({
    id: "acc1", provider: "google", display_email: "student@example.edu", status: "connected", oauth_mode: "testing",
    reauth_by: null, scopes: [], selection_consent: { version: "1.0", text: "x" }, calendars: [],
    drive_granted: true, drive_files: state.files, reauth_warn_from: null, gmail: gmailPart(), tasks: tasksPart(),
    contacts: contactsPart(),
  });

  // The Picker stand-in answers its opener exactly as the stub does, from its own origin.
  await context.route(`${PICKER}**`, (route) =>
    route.fulfill({
      contentType: "text/html",
      body: `<!doctype html><html lang="en"><title>Picker</title><button id="pick">Select</button><script>
        const origin = new URL(location.href).searchParams.get("origin");
        document.getElementById("pick").onclick = () => {
          window.opener.postMessage({ action: "picked", docs: [{ id: "plan01", name: "Project plan", mimeType: "application/vnd.google-apps.document" }] }, origin);
          window.close();
        };</script></html>`,
    }),
  );
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/connections") return json(route, 200, [connection()]);
    if (path === "/api/v1/connections/drive/picker" && method === "GET") {
      return json(route, 200, {
        account_id: "acc1", drive_granted: true, available: true, developer_key: null, app_id: null, client_id: null,
        scope: "https://www.googleapis.com/auth/drive.file", picker_url: PICKER,
        consent: { version: "1.0", text: "Autonoetic may read this Google Drive file." },
      });
    }
    if (path === "/api/v1/connections/drive/picker" && method === "POST") {
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      state.picked.push(request.postDataJSON());
      state.files = [driveFile("plan01", "Project plan", { authority_tag: "authoritative" }), ...state.files];
      return json(route, 200, { account_id: "acc1", files: state.files });
    }
    if (path === "/api/v1/connections/google_drive/disconnect") {
      state.disconnect = request.postDataJSON();
      state.files = state.files.map((f) => ({ ...f, selected: false }));
      return json(route, 200, { account_id: "acc1", files: state.files });
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });

  await page.goto("/connections");
  await expect(page.getByRole("heading", { name: "Connections", level: 1 })).toBeVisible();
  await expect(page.getByText(/Google exports at most 10 MB/)).toBeVisible();
  await expect(page.getByText("Can't open this file")).toBeVisible();
  await expect(page.getByText("Autonoetic may read this Google Drive file.")).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("radio", { name: /Authoritative/ }).check();
  const popupOpened = page.waitForEvent("popup");
  await page.getByRole("button", { name: "Select files from Google Drive" }).click();
  const popup = await popupOpened;
  // COOP same-origin-allow-popups keeps the opener, so the Picker can answer.
  // The Picker closes itself as it answers, sometimes before the click has finished: a
  // "target closed" error then means the click worked, so it is accepted only once the
  // popup really has closed.
  const closed = popup.waitForEvent("close");
  await popup
    .getByRole("button", { name: "Select" })
    .click()
    .catch((error: unknown) => {
      if (!popup.isClosed()) throw error;
    });
  await closed;
  await expect(page.getByText("Added 1 file. Reading it now.")).toBeVisible();
  expect(state.picked).toEqual([{ account_id: "acc1", file_ids: ["plan01"], authority_tag: "authoritative" }]);
  await expect(page.getByRole("listitem").filter({ hasText: "Project plan" })).toContainText("Authoritative");

  await page.getByRole("button", { name: "Disconnect Drive" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog.getByRole("radio")).toHaveCount(3);
  await expectAccessible(page);
  await dialog.getByRole("radio", { name: /Stop and exclude/ }).check();
  await dialog.getByRole("button", { name: "Stop and exclude" }).click();
  await expect(page.getByText("Collection stopped. What was read is kept but won't be used.")).toBeVisible();
  expect(state.disconnect).toEqual({ account_id: "acc1", choice: "stop_and_exclude" });
});

test("connections: Gmail labels, sync status, the expiry warning and disconnect", async ({ page }) => {
  const labels = [
    { label_id: "INBOX", name: "INBOX", type: "system", selected: false, recommended: false },
    { label_id: "Label_2", name: "Newsletters", type: "user", selected: false, recommended: false },
    { label_id: "Label_1", name: "Autonoetic", type: "user", selected: false, recommended: true },
  ];
  const state = {
    gmail: gmailPart({ granted: true, labels }) as Record<string, unknown>,
    put: null as unknown,
    disconnect: null as unknown,
  };
  const connection = () => ({
    id: "acc1", provider: "google", display_email: "student@example.edu", status: "connected", oauth_mode: "testing",
    // Testing mode: access ends in 20 hours, so the day-before warning shows.
    reauth_by: new Date(Date.now() + 20 * 3_600_000).toISOString(),
    reauth_warn_from: new Date(Date.now() - 4 * 3_600_000).toISOString(),
    scopes: [], selection_consent: { version: "1.0", text: "x" }, calendars: [],
    drive_granted: false, drive_files: [], gmail: state.gmail, tasks: tasksPart(),
    contacts: contactsPart(),
  });
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/connections") return json(route, 200, [connection()]);
    if (path === "/api/v1/connections/gmail/labels" && method === "PUT") {
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      state.put = request.postDataJSON();
      state.gmail = {
        ...state.gmail,
        labels: labels.map((l) => ({ ...l, selected: l.label_id === "Label_1" })),
        source_id: "s-mail", collecting: true, retained_data: "usable", attachments_enabled: true,
        messages: 12, excluded: 2, sync: sync("up_to_date"),
      };
      return json(route, 200, { account_id: "acc1", ...state.gmail });
    }
    if (path === "/api/v1/connections/gmail/disconnect") {
      state.disconnect = request.postDataJSON();
      state.gmail = { ...state.gmail, collecting: false, sync: sync("disconnected") };
      return json(route, 200, { account_id: "acc1", ...state.gmail });
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });

  await page.goto("/connections");
  const gmail = page.getByRole("region", { name: /^Gmail · / });
  await expect(gmail.getByText(/^Google access ends /)).toBeVisible();
  await expect(gmail.getByText("Recommended")).toBeVisible();
  await expectAccessible(page);

  await gmail.getByRole("checkbox", { name: /Autonoetic/ }).check();
  await gmail.getByRole("checkbox", { name: /Also read attachments/ }).check();
  await expect(gmail.getByText(GMAIL_CONSENT)).toBeVisible();
  await gmail.getByRole("button", { name: "Save labels" }).click();
  await expect(gmail.getByText("Saved. Reading your labels now.")).toBeVisible();
  expect(state.put).toEqual({ account_id: "acc1", label_ids: ["Label_1"], attachments_enabled: true });
  const status = gmail.getByRole("region", { name: "Sync status" });
  await expect(status).toContainText("12 messages in use · 2 excluded");
  await expect(status).toContainText("deleted after 30 days unless labelled again");
  await expectAccessible(page);

  await gmail.getByRole("button", { name: "Disconnect Gmail" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog.getByRole("radio")).toHaveCount(3);
  await expectAccessible(page);
  await dialog.getByRole("radio", { name: /Stop and exclude/ }).check();
  await dialog.getByRole("button", { name: "Stop and exclude" }).click();
  await expect(gmail.getByText("Collection stopped. What was read is kept but won't be used.")).toBeVisible();
  expect(state.disconnect).toEqual({ account_id: "acc1", choice: "stop_and_exclude" });
});

test("connections: Google Tasks lists, their permissions and disconnect", async ({ page }) => {
  const list = (id: string, title: string, extra: Record<string, unknown> = {}) => ({
    list_id: id, title, selected: false, gone: false, source_id: null, retained_data: null, open_tasks: 0, done_tasks: 0,
    sync: null, ...extra,
  });
  const source = {
    id: "s-main", source_type: "gtasks_list", display_name: "My Tasks", connection_status: "connected",
    retained_data_policy: "usable", retrieval_blocked_reason: "none", collection_started_at: "2026-12-27T08:00:00Z",
    permissions: { chat: true, proactive: true, planning: true, actions: false, research_export: false },
    eligible: { chat: true, proactive: true, planning: true, actions: false, research_export: false },
  };
  const state = {
    tasks: tasksPart({ granted: true, lists: [list("main", "My Tasks"), list("errands", "Errands")] }) as Record<string, unknown>,
    put: null as unknown,
    denied: null as string | null,
    disconnect: null as unknown,
  };
  const connection = () => ({
    id: "acc1", provider: "google", display_email: "student@example.edu", status: "connected", oauth_mode: "testing",
    reauth_by: null, reauth_warn_from: null, scopes: [], selection_consent: { version: "1.0", text: "x" }, calendars: [],
    drive_granted: false, drive_files: [], gmail: gmailPart(), tasks: state.tasks, contacts: contactsPart(),
  });
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/connections") return json(route, 200, [connection()]);
    if (path === "/api/v1/sources") return json(route, 200, [source]);
    if (path === "/api/v1/connections/google_tasks/lists" && method === "PUT") {
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      state.put = request.postDataJSON();
      state.tasks = {
        ...state.tasks,
        lists: [
          list("errands", "Errands"),
          list("main", "My Tasks", {
            selected: true, source_id: "s-main", retained_data: "usable", open_tasks: 3, done_tasks: 2, sync: sync("up_to_date"),
          }),
        ],
      };
      return json(route, 200, { account_id: "acc1", ...state.tasks });
    }
    if (path === "/api/v1/sources/s-main/permissions/planning/deny") {
      state.denied = "planning";
      source.permissions = { ...source.permissions, planning: false };
      source.eligible = { ...source.eligible, planning: false };
      return json(route, 200, source);
    }
    if (path === "/api/v1/connections/google_tasks/disconnect") {
      state.disconnect = request.postDataJSON();
      state.tasks = {
        ...state.tasks,
        lists: (state.tasks.lists as Record<string, unknown>[]).map((l) =>
          l.source_id ? { ...l, selected: false, retained_data: "excluded" } : l,
        ),
      };
      return json(route, 200, { account_id: "acc1", ...state.tasks });
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });

  await page.goto("/connections");
  const tasks = page.getByRole("region", { name: /^Google Tasks · / });
  await expect(tasks.getByRole("checkbox", { name: "My Tasks" })).not.toBeChecked();
  await expectAccessible(page);

  await tasks.getByRole("checkbox", { name: "My Tasks" }).check();
  await expect(tasks.getByText(TASKS_CONSENT)).toBeVisible();
  await tasks.getByRole("button", { name: "Save task lists" }).click();
  await expect(tasks.getByText("Saved. Reading your lists now.")).toBeVisible();
  expect(state.put).toEqual({ account_id: "acc1", list_ids: ["main"] });
  const status = tasks.getByRole("region", { name: "My Tasks" });
  await expect(status).toContainText("3 open · 2 done");
  await status.getByText("What this list may be used for").click();
  await expectAccessible(page);
  // The switch shows what the server decided, so it changes once the answer arrives.
  await status.getByRole("switch", { name: "Planning" }).click();
  await expect(status.getByRole("switch", { name: "Planning" })).not.toBeChecked();
  await expect(status.getByRole("row", { name: /Planning/ }).getByText(/Not used: you haven.t allowed it/)).toBeVisible();
  expect(state.denied).toBe("planning");

  await tasks.getByRole("button", { name: "Disconnect Google Tasks" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog.getByRole("radio")).toHaveCount(3);
  await expectAccessible(page);
  await dialog.getByRole("radio", { name: /Stop and exclude/ }).check();
  await dialog.getByRole("button", { name: "Stop and exclude" }).click();
  await expect(tasks.getByText("Collection stopped. The tasks already read are kept but won't be used.")).toBeVisible();
  expect(state.disconnect).toEqual({ account_id: "acc1", choice: "stop_and_exclude" });
});
