import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Connection } from "@/lib/api";
import type { DriveFile, PickerConfig } from "@/lib/drive";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery, router, search } from "@/test/render";

import { ConnectionsView } from "./connections-view";

const navigateTo = vi.fn();
vi.mock("@/lib/navigation", () => ({ navigateTo: (url: string) => navigateTo(url) }));

const PICKER_ORIGIN = "http://localhost:8090";
const CONSENT_TEXT = "Autonoetic may read this Google Drive file (its name, type, owner, last editor and content).";

function sync(state: string, error_code: string | null = null): DriveFile["sync"] {
  return {
    state,
    error_code,
    last_success_at: state === "up_to_date" ? new Date(Date.now() - 3 * 60_000).toISOString() : null,
    last_attempt_at: null,
    next_sync_at: state === "up_to_date" ? new Date(Date.now() + 12 * 60_000).toISOString() : null,
    events: 0,
  };
}

function file(overrides: Partial<DriveFile> = {}): DriveFile {
  return {
    source_id: "s-plan",
    file_id: "plan01",
    name: "Project plan",
    mime_type: "application/vnd.google-apps.document",
    status: "fetched",
    reason: null,
    trashed: false,
    deleted_at_provider: false,
    authority_tag: "normal",
    selected: true,
    retained_data: "usable",
    versions: 1,
    sync: sync("up_to_date"),
    ...overrides,
  };
}

function connection(overrides: Partial<Connection> = {}): Connection {
  return {
    id: "acc1",
    provider: "google",
    display_email: "student@example.edu",
    status: "connected",
    oauth_mode: "testing",
    reauth_by: null,
    scopes: [],
    selection_consent: { version: "1.0", text: "Autonoetic may read the events of this calendar." },
    calendars: [],
    drive_granted: true,
    drive_files: [],
    reauth_warn_from: null,
    gmail: {
      granted: false,
      consent: { version: "1.0", text: "Autonoetic reads only the Gmail messages that carry a label you select here." },
      labels: [],
      source_id: null,
      collecting: false,
      retained_data: null,
      attachments_enabled: false,
      messages: 0,
      excluded: 0,
      capped: false,
      sync: null,
    },
    tasks: {
      granted: false,
      consent: { version: "1.0", text: "Autonoetic may read the tasks in the lists you select here." },
      lists: [],
    },
    contacts: {
      granted: false,
      consent: { version: "1.0", text: "Autonoetic reads your contacts' names, email addresses and organizations." },
      collecting: false,
      source_id: null,
      retained_data: null,
      contacts: 0,
      people: 0,
      sync: null,
    },
    ...overrides,
  };
}

function config(overrides: Partial<PickerConfig> = {}): PickerConfig {
  return {
    account_id: "acc1",
    drive_granted: true,
    available: true,
    developer_key: null,
    app_id: null,
    client_id: null,
    scope: "https://www.googleapis.com/auth/drive.file",
    picker_url: `${PICKER_ORIGIN}/picker`,
    consent: { version: "1.0", text: CONSENT_TEXT },
    ...overrides,
  };
}

/** A real window (an iframe's) standing in for the Picker popup, so `event.source` matches. */
function fakePopup(): Window {
  const frame = document.createElement("iframe");
  document.body.append(frame);
  return frame.contentWindow!;
}

function post(source: Window, data: unknown, origin = PICKER_ORIGIN) {
  act(() => {
    window.dispatchEvent(new MessageEvent("message", { data, origin, source }));
  });
}

beforeEach(() => {
  navigateTo.mockReset();
  router.replace.mockReset();
  search.value = new URLSearchParams();
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Connections: Google Drive", () => {
  it("asks for a Google connection first", async () => {
    mockApi({ "GET /api/v1/connections": { status: 200, body: [] } });
    const { container } = renderWithQuery(<ConnectionsView />);
    expect(await screen.findByRole("link", { name: "Connect Google on the Calendar screen" })).toHaveAttribute("href", "/calendar");
    await expectAccessible(container);
  });

  it("adds Drive to the Google connection by consent and comes back here", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection({ drive_granted: false })] },
      "POST /api/v1/connections/google_drive/start": { status: 200, body: { authorization_url: "https://accounts.example/consent?drive=1" } },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const allow = await screen.findByRole("button", { name: "Allow Drive access" });
    expect(screen.queryByRole("button", { name: "Select files from Google Drive" })).not.toBeInTheDocument();
    await expectAccessible(container);
    await userEvent.click(allow);
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://accounts.example/consent?drive=1"));
    const start = calls.find((c) => c.path.endsWith("/google_drive/start"));
    expect(start?.body).toEqual({ account_id: "acc1" });
    expect(start?.idempotencyKey).toBeTruthy();
    expect(window.sessionStorage.getItem("autonoetic.oauth-return")).toBe("/connections");
  });

  it("explains a refused Drive grant on return", async () => {
    search.value = new URLSearchParams("error=precondition_failed");
    mockApi({ "GET /api/v1/connections": { status: 200, body: [connection({ drive_granted: false })] } });
    renderWithQuery(<ConnectionsView />);
    expect(await screen.findByText(/didn't grant the access you asked for/)).toBeInTheDocument();
  });

  it("shows each picked file's sync status, with reasons for files it can't read", async () => {
    const files = [
      file({ authority_tag: "authoritative", versions: 2 }),
      file({ source_id: "s2", file_id: "big01", name: "Thesis data", mime_type: "application/vnd.google-apps.spreadsheet", status: "too_large", reason: "export_over_10mb", versions: 0 }),
      file({ source_id: "s3", file_id: "gone01", name: "Old notes", sync: sync("error", "permission_lost") }),
      file({ source_id: "s4", file_id: "bin01", name: "Draft.pdf", mime_type: "application/pdf", trashed: true, deleted_at_provider: true }),
      file({ source_id: "s5", file_id: "slides01", name: "Slides", mime_type: "application/vnd.google-apps.presentation", status: "unsupported", reason: "unsupported_google_type", versions: 0 }),
      file({ source_id: "s6", file_id: "new01", name: null, mime_type: null, status: "pending", versions: 0, sync: sync("connected") }),
      file({ source_id: "s7", file_id: "shared01", name: "Shared brief", deleted_at_provider: true }),
    ];
    mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection({ drive_files: files })] },
      "GET /api/v1/connections/drive/picker": { status: 200, body: config() },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    await screen.findByText("Project plan");
    const drive = screen.getByRole("heading", { name: /^Google Drive · / }).closest("[aria-labelledby]") as HTMLElement;
    const list = within(drive).getByRole("list");
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(7);

    expect(within(rows[0]!).getByText("Up to date")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("Authoritative")).toBeInTheDocument();
    expect(within(rows[0]!).getByText(/^2 versions · synced 3 minutes ago · next check in 12 minutes$/)).toBeInTheDocument();
    expect(within(rows[1]!).getByText("Too large")).toBeInTheDocument();
    expect(within(rows[1]!).getByText(/Google exports at most 10 MB/)).toBeInTheDocument();
    expect(within(rows[2]!).getByText("Can't open this file")).toBeInTheDocument();
    expect(within(rows[2]!).getByText(/deleted, unshared, or your access was removed/)).toBeInTheDocument();
    expect(within(rows[3]!).getByText("In Drive's trash")).toBeInTheDocument();
    expect(within(rows[4]!).getByText(/Only Google Docs and Sheets can be read/)).toBeInTheDocument();
    expect(within(rows[5]!).getByText("Drive file (not read yet)")).toBeInTheDocument();
    expect(within(rows[5]!).getByText("Reading")).toBeInTheDocument();
    expect(within(rows[6]!).getByText("Gone from Drive")).toBeInTheDocument();

    expect(await screen.findByText(CONSENT_TEXT)).toBeInTheDocument();
    await expectAccessible(container);
  });

  it("picks files in the Picker with the authority tag and accepts only the Picker's own answer", async () => {
    const popup = fakePopup();
    const open = vi.spyOn(window, "open").mockReturnValue(popup);
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection()] },
      "GET /api/v1/connections/drive/picker": { status: 200, body: config() },
      "POST /api/v1/connections/drive/picker": {
        status: 200,
        body: { account_id: "acc1", files: [file({ authority_tag: "authoritative", status: "pending", versions: 0, sync: sync("connected") })] },
      },
    });
    renderWithQuery(<ConnectionsView />);
    await screen.findByText(CONSENT_TEXT);
    await userEvent.click(screen.getByRole("radio", { name: /Authoritative/ }));
    await userEvent.click(screen.getByRole("button", { name: "Select files from Google Drive" }));

    await waitFor(() => expect(open).toHaveBeenCalled());
    const opened = new URL(open.mock.calls[0]![0] as string);
    expect(`${opened.origin}${opened.pathname}`).toBe(`${PICKER_ORIGIN}/picker`);
    expect(opened.searchParams.get("origin")).toBe(window.location.origin);

    // Another site, or another window, can't pick files for the user.
    post(popup, { action: "picked", docs: [{ id: "evil01" }] }, "https://evil.example");
    post(window, { action: "picked", docs: [{ id: "evil02" }] });
    // The Picker's answer: only well-formed IDs are taken.
    post(popup, { action: "picked", docs: [{ id: "plan01", name: "Project plan", mimeType: "x" }, { id: "../etc" }, { name: "no id" }] });

    expect(await screen.findByText("Added 1 file. Reading it now.")).toBeInTheDocument();
    const picks = calls.filter((c) => c.method === "POST" && c.path === "/api/v1/connections/drive/picker");
    expect(picks).toHaveLength(1);
    expect(picks[0]?.body).toEqual({ account_id: "acc1", file_ids: ["plan01"], authority_tag: "authoritative" });
    expect(picks[0]?.idempotencyKey).toBeTruthy();
    expect(await screen.findByText("Reading")).toBeInTheDocument();
  });

  it("records nothing when the Picker is closed or cancelled", async () => {
    const popup = { closed: false } as unknown as Window;
    vi.spyOn(window, "open").mockReturnValue(popup);
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection()] },
      "GET /api/v1/connections/drive/picker": { status: 200, body: config() },
    });
    renderWithQuery(<ConnectionsView />);
    await screen.findByText(CONSENT_TEXT);
    await userEvent.click(screen.getByRole("button", { name: "Select files from Google Drive" }));
    (popup as { closed: boolean }).closed = true;
    expect(await screen.findByText("No files picked.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("says when the browser blocks the Picker window", async () => {
    vi.spyOn(window, "open").mockReturnValue(null);
    mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection()] },
      "GET /api/v1/connections/drive/picker": { status: 200, body: config() },
    });
    renderWithQuery(<ConnectionsView />);
    await screen.findByText(CONSENT_TEXT);
    await userEvent.click(screen.getByRole("button", { name: "Select files from Google Drive" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Allow pop-ups for this site/);
  });

  it("says when the Picker isn't set up on this server", async () => {
    mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection()] },
      "GET /api/v1/connections/drive/picker": { status: 200, body: config({ available: false, picker_url: null }) },
    });
    renderWithQuery(<ConnectionsView />);
    expect(await screen.findByText("The Google file picker isn't set up on this server yet.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Select files from Google Drive" })).toBeDisabled();
  });

  it("offers a reconnect that comes back here when Google access expired", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection({ status: "reauth_required", drive_files: [file({ sync: sync("reauth_required") })] })] },
      "POST /api/v1/connections/acc1/reauthorize": { status: 200, body: { authorization_url: "https://accounts.example/again" } },
    });
    renderWithQuery(<ConnectionsView />);
    await screen.findAllByText("Google access expired", { selector: "p" });
    const drive = screen.getByRole("heading", { name: /^Google Drive · / }).closest("[aria-labelledby]") as HTMLElement;
    expect(within(drive).getByText("Google access expired", { selector: "p" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Select files from Google Drive" })).not.toBeInTheDocument();
    await userEvent.click(within(drive).getByRole("button", { name: "Reconnect" }));
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://accounts.example/again"));
    expect(calls.some((c) => c.path === "/api/v1/connections/acc1/reauthorize")).toBe(true);
    expect(window.sessionStorage.getItem("autonoetic.oauth-return")).toBe("/connections");
  });

  it("disconnects Drive with one of three choices, after a confirmation", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection({ drive_files: [file(), file({ source_id: "s2", file_id: "n1", name: "Notes" })] })] },
      "GET /api/v1/connections/drive/picker": { status: 200, body: config() },
      "POST /api/v1/connections/google_drive/disconnect": {
        status: 200,
        body: { account_id: "acc1", files: [file({ selected: false, retained_data: "delete_requested", versions: 1 }), file({ source_id: "s2", file_id: "n1", name: "Notes", selected: false, retained_data: "delete_requested", versions: 0 })] },
      },
    });
    renderWithQuery(<ConnectionsView />);
    await userEvent.click(await screen.findByRole("button", { name: "Disconnect Drive" }));

    const dialog = await screen.findByRole("alertdialog", { name: "Disconnect Google Drive?" });
    const radios = within(dialog).getAllByRole("radio");
    expect(radios.map((r) => r.closest("label")?.textContent?.split(" — ")[0])).toEqual([
      "Stop collection",
      "Stop and exclude",
      "Stop and delete",
    ]);
    expect(within(dialog).getByRole("radio", { name: /Stop collection/ })).toBeChecked(); // the safe default
    await expectAccessible(document.body);
    await userEvent.click(within(dialog).getByRole("radio", { name: /Stop and delete/ }));
    expect(within(dialog).getByText(/can't be undone/)).toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/google_drive/disconnect"))).toBe(false); // not before confirming
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop and delete" }));

    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/google_drive/disconnect"))).toBe(true));
    const sent = calls.find((c) => c.path.endsWith("/google_drive/disconnect"));
    expect(sent?.body).toEqual({ account_id: "acc1", choice: "stop_and_delete" });
    expect(sent?.idempotencyKey).toBeTruthy();
    expect(await screen.findByText(/Deleting what was read/)).toBeInTheDocument();
    expect(screen.getByText("Deleting")).toBeInTheDocument();
    expect(screen.getByText("Deleted from Autonoetic")).toBeInTheDocument();
  });

  it("stops one file, and cancelling the dialog changes nothing", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection({ drive_files: [file(), file({ source_id: "s2", file_id: "n1", name: "Notes" })] })] },
      "GET /api/v1/connections/drive/picker": { status: 200, body: config() },
      "POST /api/v1/connections/google_drive/disconnect": {
        status: 200,
        body: { account_id: "acc1", files: [file(), file({ source_id: "s2", file_id: "n1", name: "Notes", selected: false, retained_data: "excluded" })] },
      },
    });
    renderWithQuery(<ConnectionsView />);
    await userEvent.click(await screen.findByRole("button", { name: "Stop collecting Notes" }));
    let dialog = await screen.findByRole("alertdialog", { name: "Stop collecting “Notes”?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());

    await userEvent.click(screen.getByRole("button", { name: "Stop collecting Notes" }));
    dialog = await screen.findByRole("alertdialog");
    await userEvent.click(within(dialog).getByRole("radio", { name: /Stop and exclude/ }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop and exclude" }));
    await waitFor(() => expect(screen.getByText("Excluded")).toBeInTheDocument());
    const sent = calls.filter((c) => c.path.endsWith("/google_drive/disconnect"));
    expect(sent.map((c) => c.body)).toEqual([{ account_id: "acc1", choice: "stop_and_exclude", source_ids: ["s2"] }]);
    expect(screen.queryByRole("button", { name: "Stop collecting Notes" })).not.toBeInTheDocument();
  });
});
