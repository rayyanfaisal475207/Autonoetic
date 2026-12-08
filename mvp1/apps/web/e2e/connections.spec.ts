import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";

/** Connections: Google Drive (MVP2 4) against a small stateful API mock and a Picker stand-in. */

const ME = { id: "u1", email: "a@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: "1.0", granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];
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
    drive_granted: true, drive_files: state.files,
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
  await popup.getByRole("button", { name: "Select" }).click();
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
