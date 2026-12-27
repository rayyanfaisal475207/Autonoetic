import { describe, expect, it } from "vitest";

import { selectableLists, type TaskList, taskListCounts, taskListView, tasksBusy } from "@/lib/tasks";

function list(overrides: Partial<TaskList> = {}): TaskList {
  return {
    list_id: "main",
    title: "My Tasks",
    selected: true,
    gone: false,
    source_id: "s-main",
    retained_data: "usable",
    open_tasks: 3,
    done_tasks: 2,
    sync: { state: "up_to_date", error_code: null, last_success_at: null, last_attempt_at: null, next_sync_at: null, events: 0 },
    ...overrides,
  };
}

const sync = (state: string, error_code: string | null = null) => ({ ...list().sync!, state, error_code });

describe("Google Tasks list status", () => {
  it("puts the user's own choices first", () => {
    expect(taskListView(list({ retained_data: "delete_requested" }))).toMatchObject({ text: "Deleting", busy: true });
    expect(taskListView(list({ retained_data: "deleted", open_tasks: 0, done_tasks: 0 })).text).toBe("Deleted from Autonoetic");
    expect(taskListView(list({ retained_data: "excluded" })).text).toBe("Excluded");
    expect(taskListView(list({ selected: false })).text).toBe("Not collecting");
    expect(taskListView(list({ selected: false, source_id: null, retained_data: null, sync: null })).text).toBe("Not selected");
    expect(taskListView(list({ gone: true, selected: false })).text).toBe("Removed in Google");
  });

  it("follows a first sync and explains delays, expiry and refusal", () => {
    expect(taskListView(list({ sync: null }))).toMatchObject({ text: "First sync pending", busy: true });
    expect(taskListView(list({ sync: sync("syncing") })).busy).toBe(true);
    expect(taskListView(list()).text).toBe("Up to date");
    expect(taskListView(list({ sync: sync("delayed", "cursor_invalid") })).detail).toMatch(/whole list again/);
    expect(taskListView(list({ sync: sync("delayed", "something_new") })).detail).toMatch(/Retrying on the next sync/);
    expect(taskListView(list({ sync: sync("reauth_required") })).tone).toBe("warning");
    const refused = taskListView(list({ sync: sync("error", "permission_lost") }));
    expect(refused).toMatchObject({ text: "Google Tasks refused access", tone: "bad" });
  });

  it("counts open and done tasks with the sync times", () => {
    const now = new Date("2026-12-27T10:00:00Z");
    const timed = list({
      sync: { ...sync("up_to_date"), last_success_at: "2026-12-27T09:57:00Z", next_sync_at: "2026-12-27T10:12:00Z" },
    });
    expect(taskListCounts(timed, now)).toBe("3 open · 2 done · synced 3 minutes ago · next check in 12 minutes");
    expect(taskListCounts(list({ selected: false, sync: null }), now)).toBe("3 open · 2 done");
  });

  it("offers only lists Google still has, by title, and knows when to follow", () => {
    const part = {
      granted: true,
      consent: { version: "1.0", text: "t" },
      lists: [list({ list_id: "z", title: "Zebra" }), list({ list_id: "g", title: "Gone", gone: true }), list({ list_id: "a", title: "Alpha" })],
    };
    expect(selectableLists(part).map((l) => l.title)).toEqual(["Alpha", "Zebra"]);
    expect(tasksBusy(part)).toBe(false);
    expect(tasksBusy({ ...part, lists: [list({ sync: null })] })).toBe(true);
  });
});
