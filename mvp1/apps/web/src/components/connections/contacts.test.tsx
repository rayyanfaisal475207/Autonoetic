import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Connection, Source } from "@/lib/api";
import type { ContactsPart } from "@/lib/contacts";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery, search } from "@/test/render";

import { ConnectionsView } from "./connections-view";

const navigateTo = vi.fn();
vi.mock("@/lib/navigation", () => ({ navigateTo: (url: string) => navigateTo(url) }));

const CONSENT_TEXT = "Autonoetic reads your Google contacts' names, email addresses and organizations, and nothing else.";

function contacts(overrides: Partial<ContactsPart> = {}): ContactsPart {
  return {
    granted: false,
    consent: { version: "1.0", text: CONSENT_TEXT },
    collecting: false,
    source_id: null,
    retained_data: null,
    contacts: 0,
    people: 0,
    sync: null,
    ...overrides,
  };
}

const COLLECTING = contacts({
  granted: true,
  collecting: true,
  source_id: "s-contacts",
  retained_data: "usable",
  contacts: 4,
  people: 3,
  sync: {
    state: "up_to_date",
    error_code: null,
    last_success_at: new Date(Date.now() - 3 * 60_000).toISOString(),
    last_attempt_at: null,
    next_sync_at: new Date(Date.now() + 12 * 60_000).toISOString(),
    events: 0,
  },
});

const SOURCE = {
  id: "s-contacts",
  source_type: "contacts",
  display_name: "Google Contacts",
  connection_status: "connected",
  retained_data_policy: "usable",
  retrieval_blocked_reason: "none",
  collection_started_at: "2026-12-27T08:00:00Z",
  permissions: { chat: true, proactive: true, planning: true, actions: false, research_export: false },
  eligible: { chat: true, proactive: true, planning: true, actions: false, research_export: false },
} as unknown as Source;

function connection(part: ContactsPart, overrides: Partial<Connection> = {}): Connection {
  return {
    id: "acc1",
    provider: "google",
    display_email: "student@example.edu",
    status: "connected",
    oauth_mode: "testing",
    reauth_by: null,
    reauth_warn_from: null,
    scopes: [],
    selection_consent: { version: "1.0", text: "x" },
    calendars: [],
    drive_granted: true,
    drive_files: [],
    gmail: {
      granted: false,
      consent: { version: "1.0", text: "g" },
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
    tasks: { granted: false, consent: { version: "1.0", text: "t" }, lists: [] },
    contacts: part,
    ...overrides,
  };
}

function contactsCard(): HTMLElement {
  return screen.getByRole("heading", { name: /^Google Contacts · / }).closest("[aria-labelledby]") as HTMLElement;
}

const PICKER_404 = { status: 404, body: { status: 404, code: "not_found" } };

beforeEach(() => {
  navigateTo.mockReset();
  search.value = new URLSearchParams();
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Connections: Google Contacts", () => {
  it("shows the consent before access and adds Contacts by consent", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(contacts())] },
      "GET /api/v1/connections/drive/picker": PICKER_404,
      "POST /api/v1/connections/google_contacts/start": { status: 200, body: { authorization_url: "https://accounts.example/contacts" } },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const connect = await screen.findByRole("button", { name: "Connect Google Contacts" });
    const card = contactsCard();
    expect(within(card).getByText(CONSENT_TEXT)).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "Collect contacts" })).not.toBeInTheDocument();
    await expectAccessible(container);

    await userEvent.click(connect);
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://accounts.example/contacts"));
    const start = calls.find((c) => c.path === "/api/v1/connections/google_contacts/start");
    expect(start?.body).toEqual({ account_id: "acc1" });
    expect(start?.idempotencyKey).toBeTruthy();
    expect(window.sessionStorage.getItem("autonoetic.oauth-return")).toBe("/connections");
  });

  it("reads nothing until the user starts collecting, with the consent shown", async () => {
    let current = contacts({ granted: true });
    const started = contacts({ granted: true, collecting: true, source_id: "s-contacts", retained_data: "usable" });
    const calls = mockApi({
      "GET /api/v1/connections": () => ({ status: 200, body: [connection(current)] }),
      "GET /api/v1/connections/drive/picker": PICKER_404,
      "GET /api/v1/sources": { status: 200, body: [SOURCE] },
      "PUT /api/v1/connections/google_contacts": () => {
        current = started;
        return { status: 200, body: { account_id: "acc1", ...started } };
      },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const collect = await screen.findByRole("button", { name: "Collect contacts" });
    const card = contactsCard();
    expect(within(card).getByText(CONSENT_TEXT)).toBeInTheDocument();
    expect(within(card).queryByRole("region", { name: "Your contacts" })).not.toBeInTheDocument();
    await expectAccessible(container);

    await userEvent.click(collect);
    expect(await within(card).findByText("Collecting. Reading your contacts now.")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toEqual({ account_id: "acc1", collect: true });
    expect(put?.idempotencyKey).toBeTruthy();
    const status = await screen.findByRole("region", { name: "Your contacts" });
    expect(within(status).getByText("First sync pending")).toBeInTheDocument();
  });

  it("shows counts and sync status, and the permissions per purpose", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(COLLECTING)] },
      "GET /api/v1/connections/drive/picker": PICKER_404,
      "GET /api/v1/sources": { status: 200, body: [SOURCE] },
      "POST /api/v1/sources/s-contacts/permissions/chat/deny": {
        status: 200,
        body: { ...SOURCE, permissions: { ...SOURCE.permissions, chat: false }, eligible: { ...SOURCE.eligible, chat: false } },
      },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const status = await screen.findByRole("region", { name: "Your contacts" });
    expect(within(status).getByText("Up to date")).toBeInTheDocument();
    expect(
      within(status).getByText(/^4 contacts · 3 people · synced 3 minutes ago · next check in 12 minutes$/),
    ).toBeInTheDocument();
    await userEvent.click(await within(status).findByText("What your contacts may be used for"));
    const chat = await within(status).findByRole("switch", { name: "Chat" });
    expect(chat).toBeChecked();
    await expectAccessible(container);

    await userEvent.click(chat);
    const row = chat.closest("tr") as HTMLElement;
    expect(await within(row).findByText(/Not used: you haven.t allowed it/)).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/v1/sources/s-contacts/permissions/chat/deny")).toBe(true);
  });

  it("offers three disconnect choices and records the one chosen", async () => {
    const after = { ...COLLECTING, collecting: false, retained_data: "delete_requested" };
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(COLLECTING)] },
      "GET /api/v1/connections/drive/picker": PICKER_404,
      "GET /api/v1/sources": { status: 200, body: [SOURCE] },
      "POST /api/v1/connections/google_contacts/disconnect": { status: 200, body: { account_id: "acc1", ...after } },
    });
    renderWithQuery(<ConnectionsView />);
    await userEvent.click(await screen.findByRole("button", { name: "Disconnect Google Contacts" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getAllByRole("radio")).toHaveLength(3);
    await userEvent.click(within(dialog).getByRole("radio", { name: /Stop and delete/ }));
    expect(within(dialog).getByText(/can.t be undone/)).toBeInTheDocument();
    await expectAccessible(dialog);
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop and delete" }));
    expect(await screen.findByText("Collection stopped. Deleting the contacts Autonoetic read.")).toBeInTheDocument();
    const posted = calls.find((c) => c.path === "/api/v1/connections/google_contacts/disconnect");
    expect(posted?.body).toEqual({ account_id: "acc1", choice: "stop_and_delete" });
    expect(within(await screen.findByRole("region", { name: "Your contacts" })).getByText("Deleting")).toBeInTheDocument();
  });

  it("says when Google was reconnected without Contacts", async () => {
    mockApi({
      "GET /api/v1/connections": {
        status: 200,
        body: [connection({ ...COLLECTING, granted: false, sync: { ...COLLECTING.sync!, state: "reauth_required" } })],
      },
      "GET /api/v1/connections/drive/picker": PICKER_404,
      "GET /api/v1/sources": { status: 200, body: [SOURCE] },
    });
    renderWithQuery(<ConnectionsView />);
    expect(await screen.findByText("Google Contacts access not renewed")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Allow Google Contacts again" })).toBeInTheDocument();
  });
});
