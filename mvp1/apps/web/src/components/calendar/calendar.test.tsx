import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Connection } from "@/lib/api";
import { mockApi, renderWithQuery, router, search } from "@/test/render";

import { CalendarView } from "./calendar-view";

const navigateTo = vi.fn();
vi.mock("@/lib/navigation", () => ({ navigateTo: (url: string) => navigateTo(url) }));

const ME = { status: 200, body: { id: "u1", email: "a@example.edu", display_name: "A", timezone: "Asia/Karachi", data_class: "synthetic" } };
const CONSENT = { version: "1.0", text: "Autonoetic may read the events of this calendar." };

function connection(overrides: Partial<Connection> = {}): Connection {
  return {
    id: "acc1",
    provider: "google",
    display_email: "student@example.edu",
    status: "connected",
    oauth_mode: "testing",
    reauth_by: "2026-12-02T08:00:00Z",
    scopes: [],
    selection_consent: CONSENT,
    drive_granted: false,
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
    calendars: [
      { calendar_id: "student@example.edu", display_name: "student@example.edu", primary: true, access_role: "owner", time_zone: "Asia/Karachi", selected: true, source_id: "s1",
        sync: { state: "up_to_date", error_code: null, last_success_at: new Date().toISOString(), last_attempt_at: null, next_sync_at: null, events: 5 } },
      { calendar_id: "family", display_name: "Family", primary: false, access_role: "reader", time_zone: null, selected: false, source_id: null, sync: null },
    ],
    ...overrides,
  };
}

beforeEach(() => {
  navigateTo.mockReset();
  router.replace.mockReset();
  window.sessionStorage.clear();
  search.value = new URLSearchParams();
});

describe("CalendarView", () => {
  it("offers to connect and sends the browser to Google", async () => {
    const calls = mockApi({
      "GET /api/v1/me": ME,
      "GET /api/v1/connections": { status: 200, body: [] },
      "POST /api/v1/connections/google/start": { status: 200, body: { authorization_url: "https://accounts.example/consent?x=1" } },
    });
    renderWithQuery(<CalendarView />);
    await userEvent.click(await screen.findByRole("button", { name: "Connect Google Calendar" }));
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://accounts.example/consent?x=1"));
    expect(calls.find((c) => c.path.endsWith("/google/start"))?.idempotencyKey).toBeTruthy();
  });

  it("says when Google isn't configured on the server", async () => {
    mockApi({
      "GET /api/v1/me": ME,
      "GET /api/v1/connections": { status: 200, body: [] },
      "POST /api/v1/connections/google/start": { status: 503, body: { status: 503, code: "service_unavailable" } },
    });
    renderWithQuery(<CalendarView />);
    await userEvent.click(await screen.findByRole("button", { name: "Connect Google Calendar" }));
    expect(await screen.findByText("Google Calendar isn't set up on this server yet.")).toBeInTheDocument();
    expect(navigateTo).not.toHaveBeenCalled();
  });

  it("forwards a return from Google to Connections when the Drive flow started there", async () => {
    window.sessionStorage.setItem("autonoetic.oauth-return", "/connections");
    search.value = new URLSearchParams("error=precondition_failed");
    mockApi({ "GET /api/v1/me": ME, "GET /api/v1/connections": { status: 200, body: [] } });
    renderWithQuery(<CalendarView />);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/connections?error=precondition_failed"));
    expect(window.sessionStorage.getItem("autonoetic.oauth-return")).toBeNull();
    expect(screen.queryByText(/needs both boxes/)).not.toBeInTheDocument();
  });

  it("connecting Google Calendar clears a Drive return left from an abandoned flow", async () => {
    window.sessionStorage.setItem("autonoetic.oauth-return", "/connections");
    mockApi({
      "GET /api/v1/me": ME,
      "GET /api/v1/connections": { status: 200, body: [] },
      "POST /api/v1/connections/google/start": { status: 200, body: { authorization_url: "https://accounts.example/consent" } },
    });
    renderWithQuery(<CalendarView />);
    await userEvent.click(await screen.findByRole("button", { name: "Connect Google Calendar" }));
    await waitFor(() => expect(navigateTo).toHaveBeenCalled());
    expect(window.sessionStorage.getItem("autonoetic.oauth-return")).toBeNull();
  });

  it("explains a failed return from Google", async () => {
    search.value = new URLSearchParams("error=precondition_failed");
    mockApi({ "GET /api/v1/me": ME, "GET /api/v1/connections": { status: 200, body: [] } });
    renderWithQuery(<CalendarView />);
    expect(await screen.findByText(/needs both boxes/)).toBeInTheDocument();
  });

  it("shows sync status and the consent text, and saves the calendar choice", async () => {
    const calls = mockApi({
      "GET /api/v1/me": ME,
      "GET /api/v1/connections": { status: 200, body: [connection()] },
      "GET /api/v1/calendar/events": { status: 200, body: [] },
      "PUT /api/v1/connections/acc1/calendars": (call) => ({
        status: 200,
        body: connection({
          calendars: connection().calendars.map((c) => ({ ...c, selected: (call.body as { calendar_ids: string[] }).calendar_ids.includes(c.calendar_id) })),
        }),
      }),
    });
    renderWithQuery(<CalendarView />);
    expect(await screen.findByText("Up to date")).toBeInTheDocument();
    expect(screen.getByText(/5 events · synced/)).toBeInTheDocument();
    expect(screen.getByText(CONSENT.text)).toBeInTheDocument();
    expect(screen.getByText(/Reconnect by/)).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save choice" });
    expect(save).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /Family/ }));
    await userEvent.click(save);
    expect(await screen.findByText(/Saved. Newly selected calendars sync now./)).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ calendar_ids: ["student@example.edu", "family"] });
  });

  it("disconnects with the chosen option", async () => {
    const calls = mockApi({
      "GET /api/v1/me": ME,
      "GET /api/v1/connections": { status: 200, body: [connection()] },
      "GET /api/v1/calendar/events": { status: 200, body: [] },
      "POST /api/v1/connections/acc1/disconnect": { status: 200, body: connection({ status: "disconnected" }) },
    });
    renderWithQuery(<CalendarView />);
    await userEvent.click(await screen.findByRole("button", { name: "Disconnect" }));
    const dialog = await screen.findByRole("alertdialog");
    await userEvent.click(within(dialog).getByRole("radio", { name: /Stop and exclude/ }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Disconnect" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/disconnect"))?.body).toEqual({ choice: "stop_and_exclude" }));
  });

  it("offers Stop and delete, and says where to follow the deletion", async () => {
    const calls = mockApi({
      "GET /api/v1/me": ME,
      "GET /api/v1/connections": { status: 200, body: [connection()] },
      "GET /api/v1/calendar/events": { status: 200, body: [] },
      "POST /api/v1/connections/acc1/disconnect": { status: 200, body: connection({ status: "disconnected" }) },
    });
    renderWithQuery(<CalendarView />);
    await userEvent.click(await screen.findByRole("button", { name: "Disconnect" }));
    const dialog = await screen.findByRole("alertdialog");
    await userEvent.click(within(dialog).getByRole("radio", { name: /Stop and delete/ }));
    expect(within(dialog).getByText(/Recent deletions/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Disconnect" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/disconnect"))?.body).toEqual({ choice: "stop_and_delete" }));
  });

  it("shows sync progress and the items that couldn't be processed, with retry and discard", async () => {
    const health = {
      progress: { initial_complete: true, since: null, runs: 2, items_seen: 7, items_changed: 5, items_deleted: 0, items_stored: 5 },
      failed_items: 2,
    };
    const base = connection();
    const withHealth = connection({
      calendars: base.calendars.map((c) => (c.sync ? { ...c, sync: { ...c.sync, ...health } } : c)),
    });
    const calls = mockApi({
      "GET /api/v1/me": ME,
      "GET /api/v1/connections": { status: 200, body: [withHealth] },
      "GET /api/v1/calendar/events": { status: 200, body: [] },
      "POST /api/v1/sources/s1/failures/retry": { status: 200, body: { resolved: 2, sync_requested: true } },
      "POST /api/v1/sources/s1/failures/discard": { status: 200, body: { resolved: 2, sync_requested: false } },
    });
    renderWithQuery(<CalendarView />);
    expect(await screen.findByText("First sync complete · 5 items stored")).toBeInTheDocument();
    const group = screen.getByRole("group", { name: "Items that couldn't be processed" });
    expect(within(group).getByText("2 items couldn't be processed")).toBeInTheDocument();
    await userEvent.click(within(group).getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Reading the source again.")).toBeInTheDocument();
    await userEvent.click(within(group).getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/failures/discard"))).toBe(true));
    expect(calls.find((c) => c.path.endsWith("/failures/retry"))?.body).toEqual({});
  });

  it("asks to reconnect when Google access expired", async () => {
    mockApi({
      "GET /api/v1/me": ME,
      "GET /api/v1/connections": { status: 200, body: [connection({ status: "reauth_required" })] },
      "GET /api/v1/calendar/events": { status: 200, body: [] },
      "POST /api/v1/connections/acc1/reauthorize": { status: 200, body: { authorization_url: "https://accounts.example/again" } },
    });
    renderWithQuery(<CalendarView />);
    expect(await screen.findByText("Google access expired")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reconnect" }));
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://accounts.example/again"));
  });

  it("lists the week's events by day, with cancelled occurrences marked", async () => {
    const base = { source_id: "s1", calendar: "student@example.edu", location: null, all_day: false, start_date: null, end_date: null, time_zone: "Asia/Karachi", recurrence: [] as string[], recurring_event_id: null as string | null, original_start_at: null as string | null, original_start_date: null };
    const today = new Date();
    today.setHours(12, 0, 0, 0);
    mockApi({
      "GET /api/v1/me": ME,
      "GET /api/v1/connections": { status: 200, body: [connection()] },
      "GET /api/v1/calendar/events": {
        status: 200,
        body: [
          { ...base, id: "e1", title: "CS-401 lecture", status: "confirmed", start_at: today.toISOString(), end_at: new Date(today.getTime() + 5400_000).toISOString(), recurrence: ["RRULE:FREQ=WEEKLY;BYDAY=MO"], location: "Room 2.14" },
          { ...base, id: "e2", title: null, status: "cancelled", start_at: null, end_at: null, recurring_event_id: "e1", original_start_at: today.toISOString() },
        ],
      },
    });
    renderWithQuery(<CalendarView />);
    expect(await screen.findByText("CS-401 lecture")).toBeInTheDocument();
    const repeating = screen.getByRole("region", { name: "Repeating" });
    expect(repeating).toHaveTextContent("CS-401 lecture");
    expect(repeating).toHaveTextContent(/Weekly on Mon ·/);
    expect(screen.getByText("Cancelled occurrence")).toBeInTheDocument();
    expect(screen.getByText("Cancelled")).toBeInTheDocument();
  });
});
