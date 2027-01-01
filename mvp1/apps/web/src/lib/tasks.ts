import type { components } from "@autonoetic/api-client";

import { relative, type Tone } from "@/lib/calendar";

export type TasksPart = components["schemas"]["TasksOut"];
export type TaskList = components["schemas"]["TaskListOut"];
export type TasksDisconnectChoice = components["schemas"]["DisconnectChoiceIn"];

export interface TaskListView {
  text: string;
  tone: Tone;
  /** A first sync, a sync or a deletion is running: the screen follows it. */
  busy: boolean;
  /** Why, and what the user can do. */
  detail: string | null;
}

/** Why a Tasks sync is delayed (``SyncStatusOut.error_code``), in the user's words. */
const DELAYS: Record<string, string> = {
  rate_limited: "Google Tasks asked Autonoetic to slow down. Reading continues on the next sync.",
  http_429: "Google Tasks asked Autonoetic to slow down. Reading continues on the next sync.",
  timeout: "Google Tasks didn't answer in time. Retrying on the next sync.",
  cursor_invalid: "Google asked Autonoetic to read the whole list again. That is done on the next sync.",
};

/** One list's state as the API reports it. The user's own choices come first. */
export function taskListView(list: TaskList): TaskListView {
  if (list.retained_data === "delete_requested" || list.retained_data === "deleted") {
    return list.open_tasks + list.done_tasks > 0
      ? { text: "Deleting", tone: "neutral", busy: true, detail: "Removing every task Autonoetic read, and checking that none is left." }
      : { text: "Deleted from Autonoetic", tone: "neutral", busy: false, detail: "Your Google Tasks are untouched." };
  }
  if (list.retained_data === "excluded") {
    return { text: "Excluded", tone: "neutral", busy: false, detail: "What was read is kept, but never used. Select the list again to use it." };
  }
  if (list.gone) {
    return { text: "Removed in Google", tone: "neutral", busy: false, detail: "Google Tasks no longer lists it." };
  }
  if (!list.selected) {
    return list.source_id === null
      ? { text: "Not selected", tone: "neutral", busy: false, detail: null }
      : { text: "Not collecting", tone: "neutral", busy: false, detail: "No new changes are read. What was read stays usable." };
  }
  const sync = list.sync;
  if (!sync) return { text: "First sync pending", tone: "neutral", busy: true, detail: null };
  switch (sync.state) {
    case "up_to_date":
      return { text: "Up to date", tone: "good", busy: false, detail: null };
    case "connected":
      return { text: "First sync pending", tone: "neutral", busy: true, detail: null };
    case "syncing":
      return { text: "Syncing", tone: "neutral", busy: true, detail: null };
    case "reauth_required":
      return { text: "Google access expired", tone: "warning", busy: false, detail: "Reconnect Google to continue. What was read is kept." };
    case "delayed":
      return {
        text: "Delayed",
        tone: "warning",
        busy: false,
        detail: DELAYS[sync.error_code ?? ""] ?? "Google Tasks couldn't be read this time. Retrying on the next sync.",
      };
    case "error":
      return sync.error_code === "permission_lost"
        ? {
            text: "Google Tasks refused access",
            tone: "bad",
            busy: false,
            detail: "Google no longer lets Autonoetic read this list. Allow Google Tasks again to continue.",
          }
        : { text: "Sync failed", tone: "bad", busy: false, detail: "Autonoetic tries again at the next sync. If this keeps happening, disconnect and connect again." };
    default:
      return { text: "Status unknown", tone: "neutral", busy: false, detail: null };
  }
}

/** "3 open · 2 done · synced 3 minutes ago · next check in 12 minutes". */
export function taskListCounts(list: TaskList, now: Date = new Date()): string {
  const parts = [`${list.open_tasks} open`, `${list.done_tasks} done`];
  const synced = relative(list.sync?.last_success_at, now);
  if (synced) parts.push(`synced ${synced}`);
  const next = relative(list.sync?.next_sync_at, now);
  if (next && list.selected) parts.push(`next check ${next}`);
  return parts.join(" · ");
}

/** A first read, a sync or a deletion is running on some list: the screen follows it. */
export function tasksBusy(part: TasksPart): boolean {
  return part.lists.some((list) => taskListView(list).busy);
}

/** Lists the user may choose: the ones Google still lists, by title. */
export function selectableLists(part: TasksPart): TaskList[] {
  return part.lists.filter((list) => !list.gone).sort((a, b) => a.title.localeCompare(b.title));
}
