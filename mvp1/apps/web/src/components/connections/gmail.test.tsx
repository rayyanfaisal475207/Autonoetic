import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Connection } from "@/lib/api";
import type { GmailPart } from "@/lib/gmail";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery, search } from "@/test/render";

import { ConnectionsView } from "./connections-view";

const navigateTo = vi.fn();
vi.mock("@/lib/navigation", () => ({ navigateTo: (url: string) => navigateTo(url) }));

const CONSENT_TEXT =
  "Autonoetic reads only the Gmail messages that carry a label you select here. We recommend a label of its own.";

function sync(state: string, error_code: string | null = null): NonNullable<GmailPart["sync"]> {
  return {
    state,
    error_code,
    last_success_at: state === "up_to_date" ? new Date(Date.now() - 3 * 60_000).toISOString() : null,
    last_attempt_at: null,
    next_sync_at: state === "up_to_date" ? new Date(Date.now() + 12 * 60_000).toISOString() : null,
    events: 0,
  };
}

const LABELS: GmailPart["labels"] = [
  { label_id: "INBOX", name: "INBOX", type: "system", selected: false, recommended: false },
  { label_id: "Label_2", name: "Newsletters", type: "user", selected: false, recommended: false },
  { label_id: "Label_1", name: "Autonoetic", type: "user", selected: false, recommended: true },
];

function gmail(overrides: Partial<GmailPart> = {}): GmailPart {
  return {
    granted: false,
    consent: { version: "1.0", text: CONSENT_TEXT },
    labels: [],
    source_id: null,
    collecting: false,
    retained_data: null,
    attachments_enabled: false,
    messages: 0,
    excluded: 0,
    capped: false,
    sync: null,
    ...overrides,
  };
}

const COLLECTING = gmail({
  granted: true,
  labels: LABELS.map((l) => (l.label_id === "Label_1" ? { ...l, selected: true } : l)),
  source_id: "s-mail",
  collecting: true,
  retained_data: "usable",
  messages: 12,
  excluded: 2,
  sync: sync("up_to_date"),
});

function connection(part: GmailPart, overrides: Partial<Connection> = {}): Connection {
  return {
    id: "acc1",
    provider: "google",
    display_email: "student@example.edu",
    status: "connected",
    oauth_mode: "testing",
    reauth_by: new Date(Date.now() + 5 * 86_400_000).toISOString(),
    reauth_warn_from: new Date(Date.now() + 4 * 86_400_000).toISOString(),
    scopes: [],
    selection_consent: { version: "1.0", text: "x" },
    calendars: [],
    drive_granted: true,
    drive_files: [],
    gmail: part,
    tasks: { granted: false, consent: { version: "1.0", text: "x" }, lists: [] },
    contacts: { granted: false, consent: { version: "1.0", text: "c" }, collecting: false, source_id: null, retained_data: null, contacts: 0, people: 0, sync: null },
    ...overrides,
  };
}

function gmailCard(): HTMLElement {
  return screen.getByRole("heading", { name: /^Gmail · / }).closest("[aria-labelledby]") as HTMLElement;
}

beforeEach(() => {
  navigateTo.mockReset();
  search.value = new URLSearchParams();
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Connections: Gmail", () => {
  it("explains labels before connecting and adds Gmail by consent", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(gmail())] },
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
      "POST /api/v1/connections/gmail/start": { status: 200, body: { authorization_url: "https://accounts.example/gmail" } },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const connect = await screen.findByRole("button", { name: "Connect Gmail" });
    const card = gmailCard();
    expect(within(card).getByRole("heading", { name: "How Gmail works here: labels" })).toBeInTheDocument();
    expect(within(card).getByText(CONSENT_TEXT)).toBeInTheDocument();
    expect(within(card).getByText(/create a label called “Autonoetic”/)).toBeInTheDocument();
    expect(within(card).queryByRole("checkbox")).not.toBeInTheDocument(); // no labels before consent
    await expectAccessible(container);

    await userEvent.click(connect);
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://accounts.example/gmail"));
    const start = calls.find((c) => c.path === "/api/v1/connections/gmail/start");
    expect(start?.body).toEqual({ account_id: "acc1" });
    expect(start?.idempotencyKey).toBeTruthy();
    expect(window.sessionStorage.getItem("autonoetic.oauth-return")).toBe("/connections");
  });

  it("recommends the Autonoetic label, saves the selection with attachments and shows the consent", async () => {
    let current = gmail({ granted: true, labels: LABELS });
    const saved: GmailPart = { ...COLLECTING, attachments_enabled: true, excluded: 0, messages: 0, sync: sync("connected") };
    const calls = mockApi({
      "GET /api/v1/connections": () => ({ status: 200, body: [connection(current)] }),
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
      "PUT /api/v1/connections/gmail/labels": () => {
        current = saved;
        return { status: 200, body: { account_id: "acc1", ...saved } };
      },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    await screen.findByRole("checkbox", { name: /Autonoetic/ });
    const card = gmailCard();
    const boxes = within(card).getAllByRole("checkbox");
    // The recommended label first, then user labels, then system ones; then the attachment toggle.
    expect(boxes.map((b) => b.closest("label")?.textContent)).toEqual([
      expect.stringMatching(/^AutonoeticRecommended/),
      "Newsletters",
      expect.stringMatching(/^Inbox\(every message in it\)/),
      expect.stringMatching(/^Also read attachments/),
    ]);
    expect(within(card).getByRole("checkbox", { name: /Also read attachments/ })).not.toBeChecked(); // off by default
    expect(within(card).getByRole("button", { name: "Save labels" })).toBeDisabled();
    await expectAccessible(container);

    await userEvent.click(within(card).getByRole("checkbox", { name: /Autonoetic/ }));
    await userEvent.click(within(card).getByRole("checkbox", { name: /Also read attachments/ }));
    expect(within(card).getByText(CONSENT_TEXT, { selector: "p" })).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Save labels" }));

    expect(await within(card).findByText("Saved. Reading your labels now.")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toEqual({ account_id: "acc1", label_ids: ["Label_1"], attachments_enabled: true });
    expect(put?.idempotencyKey).toBeTruthy();
    const status = await screen.findByRole("region", { name: "Sync status" });
    expect(within(status).getByText("First sync pending")).toBeInTheDocument();
  });

  it("shows message counts, exclusions and sync status with reasons", async () => {
    mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection({ ...COLLECTING, capped: true, attachments_enabled: true })] },
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const status = await screen.findByRole("region", { name: "Sync status" });
    expect(within(status).getByText("Up to date")).toBeInTheDocument();
    expect(within(status).getByText(/^12 messages in use · 2 excluded · synced 3 minutes ago · next check in 12 minutes$/)).toBeInTheDocument();
    expect(within(status).getByText(/2 messages are excluded: their label was removed/)).toBeInTheDocument();
    expect(within(status).getByText(/deleted after 30 days unless labelled again/)).toBeInTheDocument();
    expect(within(status).getByText(/Only the newest 2,000 messages/)).toBeInTheDocument();
    expect(within(status).getByText(/Attachments: on/)).toBeInTheDocument();
    await expectAccessible(container);
  });

  it.each([
    ["resync_budget", /change history ran out/],
    ["quota_wait", /limit for your account was reached/],
    ["timeout", /didn't answer in time/],
  ])("explains a delayed sync (%s)", async (code, text) => {
    mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection({ ...COLLECTING, sync: sync("delayed", code) })] },
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
    });
    renderWithQuery(<ConnectionsView />);
    const status = await screen.findByRole("region", { name: "Sync status" });
    expect(within(status).getByText("Delayed")).toBeInTheDocument();
    expect(within(status).getByText(text)).toBeInTheDocument();
  });

  it("warns that deselecting a label excludes its messages", async () => {
    mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(COLLECTING)] },
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
    });
    renderWithQuery(<ConnectionsView />);
    const box = await screen.findByRole("checkbox", { name: /Autonoetic/ });
    expect(screen.queryByText(/stop being used as soon as you save/)).not.toBeInTheDocument();
    await userEvent.click(box);
    expect(screen.getByText(/stop being used as soon as you save, and are deleted after 30 days/)).toBeInTheDocument();
  });

  it("warns a day before Google access ends in Testing mode, with a reconnect", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": {
        status: 200,
        body: [
          connection(COLLECTING, {
            reauth_by: new Date(Date.now() + 20 * 3_600_000).toISOString(),
            reauth_warn_from: new Date(Date.now() - 4 * 3_600_000).toISOString(),
          }),
        ],
      },
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
      "POST /api/v1/connections/acc1/reauthorize": { status: 200, body: { authorization_url: "https://accounts.example/again" } },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const warning = await screen.findByText(/^Google access ends /);
    expect(warning.closest("[role=alert]")).toHaveTextContent(/7 days after you connect/);
    await expectAccessible(container);
    await userEvent.click(screen.getByRole("button", { name: "Reconnect now" }));
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://accounts.example/again"));
    expect(calls.some((c) => c.path === "/api/v1/connections/acc1/reauthorize")).toBe(true);
    expect(window.sessionStorage.getItem("autonoetic.oauth-return")).toBe("/connections");
  });

  it("shows no expiry warning before the day", async () => {
    mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(COLLECTING)] },
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
    });
    renderWithQuery(<ConnectionsView />);
    await screen.findByRole("region", { name: "Sync status" });
    expect(screen.queryByText(/^Google access ends /)).not.toBeInTheDocument();
  });

  it("keeps the data and offers a reconnect when access expired", async () => {
    mockApi({
      "GET /api/v1/connections": {
        status: 200,
        body: [connection({ ...COLLECTING, sync: sync("reauth_required") }, { status: "reauth_required" })],
      },
    });
    renderWithQuery(<ConnectionsView />);
    const card = await waitFor(() => gmailCard());
    expect(within(card).getByText(/What was read and your labels are kept/)).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Reconnect" })).toBeEnabled();
    expect(within(card).queryByRole("button", { name: "Save labels" })).not.toBeInTheDocument();
    expect(within(card).getAllByText("Google access expired").length).toBeGreaterThan(0);
  });

  it("asks to allow Gmail again when Google was reconnected without it", async () => {
    mockApi({
      "GET /api/v1/connections": {
        status: 200,
        body: [connection({ ...COLLECTING, granted: false, sync: sync("reauth_required") })],
      },
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
    });
    renderWithQuery(<ConnectionsView />);
    expect(await screen.findByRole("button", { name: "Allow Gmail again" })).toBeInTheDocument();
    expect(screen.getAllByText("Gmail access not renewed").length).toBeGreaterThan(0);
  });

  it("disconnects with one of three choices, after a confirmation", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(COLLECTING)] },
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
      "POST /api/v1/connections/gmail/disconnect": {
        status: 200,
        body: { account_id: "acc1", ...COLLECTING, collecting: false, retained_data: "delete_requested", sync: sync("disconnected") },
      },
    });
    renderWithQuery(<ConnectionsView />);
    await userEvent.click(await screen.findByRole("button", { name: "Disconnect Gmail" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Disconnect Gmail?" });
    expect(within(dialog).getAllByRole("radio").map((r) => r.closest("label")?.textContent?.split(" — ")[0])).toEqual([
      "Stop collection",
      "Stop and exclude",
      "Stop and delete",
    ]);
    expect(within(dialog).getByRole("radio", { name: /Stop collection/ })).toBeChecked();
    await expectAccessible(document.body);
    await userEvent.click(within(dialog).getByRole("radio", { name: /Stop and delete/ }));
    expect(within(dialog).getByText(/can't be undone/)).toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/gmail/disconnect"))).toBe(false); // not before confirming
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop and delete" }));

    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/gmail/disconnect"))).toBe(true));
    const sent = calls.find((c) => c.path.endsWith("/gmail/disconnect"));
    expect(sent?.body).toEqual({ account_id: "acc1", choice: "stop_and_delete" });
    expect(sent?.idempotencyKey).toBeTruthy();
    expect(await screen.findByText("Collection stopped. Deleting what was read.")).toBeInTheDocument();
    expect(screen.getAllByText("Deleting").length).toBeGreaterThan(0);
  });

  it("offers a label refresh when there is no Autonoetic label yet", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": {
        status: 200,
        body: [connection(gmail({ granted: true, labels: LABELS.filter((l) => !l.recommended) }))],
      },
      "GET /api/v1/connections/drive/picker": { status: 404, body: { status: 404, code: "not_found" } },
      "POST /api/v1/connections/gmail/start": { status: 200, body: { authorization_url: "https://accounts.example/refresh" } },
    });
    renderWithQuery(<ConnectionsView />);
    expect(await screen.findByText(/No “Autonoetic” label yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Refresh labels" }));
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://accounts.example/refresh"));
    expect(calls.some((c) => c.path === "/api/v1/connections/gmail/start")).toBe(true);
  });
});
