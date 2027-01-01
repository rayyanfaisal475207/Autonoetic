import type { components } from "@autonoetic/api-client";

import { relative, type Tone } from "@/lib/calendar";

export type ContactsPart = components["schemas"]["ContactsOut"];
export type ContactsDisconnectChoice = components["schemas"]["DisconnectChoiceIn"];

export interface ContactsView {
  text: string;
  tone: Tone;
  /** A first sync, a sync or a deletion is running: the screen follows it. */
  busy: boolean;
  /** Why, and what the user can do. */
  detail: string | null;
}

/** Why a Contacts sync is delayed (``SyncStatusOut.error_code``), in the user's words. */
const DELAYS: Record<string, string> = {
  rate_limited: "Google Contacts asked Autonoetic to slow down. Reading continues on the next sync.",
  http_429: "Google Contacts asked Autonoetic to slow down. Reading continues on the next sync.",
  timeout: "Google Contacts didn't answer in time. Retrying on the next sync.",
  cursor_invalid: "Google asked Autonoetic to read all your contacts again. That is done on the next sync.",
};

/** Contacts' state as the API reports it. The user's own choices come first. */
export function contactsView(part: ContactsPart): ContactsView | null {
  if (part.source_id === null) return null;
  if (part.retained_data === "delete_requested" || part.retained_data === "deleted") {
    return part.contacts > 0
      ? { text: "Deleting", tone: "neutral", busy: true, detail: "Removing every contact Autonoetic read, and checking that none is left." }
      : { text: "Deleted from Autonoetic", tone: "neutral", busy: false, detail: "Your Google Contacts are untouched." };
  }
  if (part.retained_data === "excluded") {
    return { text: "Excluded", tone: "neutral", busy: false, detail: "What was read is kept, but never used. Collect contacts again to use it." };
  }
  if (!part.collecting) {
    return { text: "Not collecting", tone: "neutral", busy: false, detail: "No new changes are read. What was read stays usable." };
  }
  const sync = part.sync;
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
        detail: DELAYS[sync.error_code ?? ""] ?? "Google Contacts couldn't be read this time. Retrying on the next sync.",
      };
    case "error":
      return sync.error_code === "permission_lost"
        ? {
            text: "Google Contacts refused access",
            tone: "bad",
            busy: false,
            detail: "Google no longer lets Autonoetic read your contacts. Allow Google Contacts again to continue.",
          }
        : { text: "Sync failed", tone: "bad", busy: false, detail: "Autonoetic tries again at the next sync. If this keeps happening, disconnect and connect again." };
    default:
      return { text: "Status unknown", tone: "neutral", busy: false, detail: null };
  }
}

/** "12 contacts · 9 people · synced 3 minutes ago · next check in 12 minutes". */
export function contactsCounts(part: ContactsPart, now: Date = new Date()): string {
  const parts = [
    `${part.contacts} ${part.contacts === 1 ? "contact" : "contacts"}`,
    `${part.people} ${part.people === 1 ? "person" : "people"}`,
  ];
  const synced = relative(part.sync?.last_success_at, now);
  if (synced) parts.push(`synced ${synced}`);
  const next = relative(part.sync?.next_sync_at, now);
  if (next && part.collecting) parts.push(`next check ${next}`);
  return parts.join(" · ");
}

/** A first read, a sync or a deletion is running: the screen follows it. */
export function contactsBusy(part: ContactsPart): boolean {
  return contactsView(part)?.busy ?? false;
}
