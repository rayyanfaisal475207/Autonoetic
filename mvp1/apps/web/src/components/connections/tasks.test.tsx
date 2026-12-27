import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Connection, Source } from "@/lib/api";
import type { TaskList, TasksPart } from "@/lib/tasks";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery, search } from "@/test/render";

import { ConnectionsView } from "./connections-view";

const navigateTo = vi.fn();
vi.mock("@/lib/navigation", () => ({ navigateTo: (url: string) => navigateTo(url) }));

const CONSENT_TEXT = "Autonoetic may read the tasks in the Google Tasks lists you select here.";

function list(id: string, title: string, overrides: Partial<TaskList> = {}): TaskList {
  return {
    list_id: id,
    title,
    selected: false,
    gone: false,
    source_id: null,
    retained_data: null,
    open_tasks: 0,
    done_tasks: 0,
    sync: null,
    ...overrides,
  };
}

function tasks(overrides: Partial<TasksPart> = {}): TasksPart {
  return { granted: false, consent: { version: "1.0", text: CONSENT_TEXT }, lists: [], ...overrides };
}

const MAIN_SELECTED = list("main", "My Tasks", {
  selected: true,
  source_id: "s-main",
  retained_data: "usable",
  open_tasks: 3,
  done_tasks: 2,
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
  id: "s-main",
  source_type: "gtasks_list",
  display_name: "My Tasks",
  connection_status: "connected",
  retained_data_policy: "usable",
  retrieval_blocked_reason: "none",
  collection_started_at: "2026-12-27T08:00:00Z",
  permissions: { chat: true, proactive: true, planning: true, actions: false, research_export: false },
  eligible: { chat: true, proactive: true, planning: true, actions: false, research_export: false },
} as unknown as Source;

function connection(part: TasksPart, overrides: Partial<Connection> = {}): Connection {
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
    tasks: part,
    contacts: { granted: false, consent: { version: "1.0", text: "c" }, collecting: false, source_id: null, retained_data: null, contacts: 0, people: 0, sync: null },
    ...overrides,
  };
}

function tasksCard(): HTMLElement {
  return screen.getByRole("heading", { name: /^Google Tasks · / }).closest("[aria-labelledby]") as HTMLElement;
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

describe("Connections: Google Tasks", () => {
  it("shows the consent before access and adds Tasks by consent", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(tasks())] },
      "GET /api/v1/connections/drive/picker": PICKER_404,
      "POST /api/v1/connections/google_tasks/start": { status: 200, body: { authorization_url: "https://accounts.example/tasks" } },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const connect = await screen.findByRole("button", { name: "Connect Google Tasks" });
    const card = tasksCard();
    expect(within(card).getByText(CONSENT_TEXT)).toBeInTheDocument();
    expect(within(card).queryByRole("checkbox")).not.toBeInTheDocument(); // no lists before consent
    await expectAccessible(container);

    await userEvent.click(connect);
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://accounts.example/tasks"));
    const start = calls.find((c) => c.path === "/api/v1/connections/google_tasks/start");
    expect(start?.body).toEqual({ account_id: "acc1" });
    expect(start?.idempotencyKey).toBeTruthy();
    expect(window.sessionStorage.getItem("autonoetic.oauth-return")).toBe("/connections");
  });

  it("preselects nothing and saves the chosen lists with the consent shown", async () => {
    let current = tasks({ granted: true, lists: [list("main", "My Tasks"), list("errands", "Errands")] });
    const saved = tasks({ granted: true, lists: [list("errands", "Errands"), { ...MAIN_SELECTED, sync: null }] });
    const calls = mockApi({
      "GET /api/v1/connections": () => ({ status: 200, body: [connection(current)] }),
      "GET /api/v1/connections/drive/picker": PICKER_404,
      "GET /api/v1/sources": { status: 200, body: [SOURCE] },
      "PUT /api/v1/connections/google_tasks/lists": () => {
        current = saved;
        return { status: 200, body: { account_id: "acc1", ...saved } };
      },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    await screen.findByRole("checkbox", { name: "My Tasks" });
    const card = tasksCard();
    const boxes = within(card).getAllByRole("checkbox");
    expect(boxes.map((b) => b.closest("label")?.textContent)).toEqual(["Errands", "My Tasks"]); // by title
    expect(boxes.every((b) => !(b as HTMLInputElement).checked)).toBe(true); // REQ-4.2-02
    expect(within(card).getByRole("button", { name: "Save task lists" })).toBeDisabled();
    await expectAccessible(container);

    await userEvent.click(within(card).getByRole("checkbox", { name: "My Tasks" }));
    expect(within(card).getByText(CONSENT_TEXT, { selector: "p" })).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Save task lists" }));

    expect(await within(card).findByText("Saved. Reading your lists now.")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toEqual({ account_id: "acc1", list_ids: ["main"] });
    expect(put?.idempotencyKey).toBeTruthy();
    const status = await screen.findByRole("region", { name: "My Tasks" });
    expect(within(status).getByText("First sync pending")).toBeInTheDocument();
  });

  it("shows each list's counts and sync status, and its permissions per purpose", async () => {
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(tasks({ granted: true, lists: [MAIN_SELECTED] }))] },
      "GET /api/v1/connections/drive/picker": PICKER_404,
      "GET /api/v1/sources": { status: 200, body: [SOURCE] },
      "POST /api/v1/sources/s-main/permissions/planning/deny": {
        status: 200,
        body: {
          ...SOURCE,
          permissions: { ...SOURCE.permissions, planning: false },
          eligible: { ...SOURCE.eligible, planning: false },
        },
      },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const status = await screen.findByRole("region", { name: "My Tasks" });
    expect(within(status).getByText("Up to date")).toBeInTheDocument();
    expect(within(status).getByText(/^3 open · 2 done · synced 3 minutes ago · next check in 12 minutes$/)).toBeInTheDocument();
    await userEvent.click(await within(status).findByText("What this list may be used for"));
    const planning = await within(status).findByRole("switch", { name: "Planning" });
    expect(planning).toBeChecked();
    expect(within(status).getByRole("switch", { name: "Research export" })).not.toBeChecked();
    await expectAccessible(container);

    await userEvent.click(planning);
    const row = planning.closest("tr") as HTMLElement;
    expect(await within(row).findByText(/Not used: you haven.t allowed it/)).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/v1/sources/s-main/permissions/planning/deny")).toBe(true);
  });

  it("offers three disconnect choices and records the one chosen", async () => {
    const after = tasks({ granted: true, lists: [{ ...MAIN_SELECTED, selected: false, retained_data: "excluded" }] });
    const calls = mockApi({
      "GET /api/v1/connections": { status: 200, body: [connection(tasks({ granted: true, lists: [MAIN_SELECTED] }))] },
      "GET /api/v1/connections/drive/picker": PICKER_404,
      "GET /api/v1/sources": { status: 200, body: [SOURCE] },
      "POST /api/v1/connections/google_tasks/disconnect": { status: 200, body: { account_id: "acc1", ...after } },
    });
    renderWithQuery(<ConnectionsView />);
    await userEvent.click(await screen.findByRole("button", { name: "Disconnect Google Tasks" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getAllByRole("radio")).toHaveLength(3);
    await userEvent.click(within(dialog).getByRole("radio", { name: /Stop and delete/ }));
    expect(within(dialog).getByText(/can.t be undone/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("radio", { name: /Stop and exclude/ }));
    await expectAccessible(dialog);
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop and exclude" }));
    expect(await screen.findByText("Collection stopped. The tasks already read are kept but won't be used.")).toBeInTheDocument();
    const posted = calls.find((c) => c.path === "/api/v1/connections/google_tasks/disconnect");
    expect(posted?.body).toEqual({ account_id: "acc1", choice: "stop_and_exclude" });
    expect(within(await screen.findByRole("region", { name: "My Tasks" })).getByText("Excluded")).toBeInTheDocument();
  });
});
