import type { components } from "@autonoetic/api-client";

import type { Connection } from "@/lib/api";
import { relative, type Tone } from "@/lib/calendar";

export type GmailPart = components["schemas"]["GmailOut"];
export type GmailLabel = components["schemas"]["GmailLabelOut"];
export type GmailDisconnectChoice = components["schemas"]["DisconnectChoiceIn"];

export const RECOMMENDED_LABEL = "Autonoetic";

export interface GmailView {
  text: string;
  tone: Tone;
  /** A first sync, a sync or a deletion is running: the screen follows it. */
  busy: boolean;
  /** Why, and what the user can do. */
  detail: string | null;
}

/** Why a Gmail sync is delayed (``SyncStatusOut.error_code``), in the user's words. */
const DELAYS: Record<string, string> = {
  resync_budget:
    "Gmail's change history ran out (it lasts about a week). Autonoetic re-reads your labels at most once a day; the next try is within 24 hours.",
  quota_wait: "Gmail's limit for your account was reached. Reading continues on the next sync, in about 15 minutes.",
  rate_limited: "Gmail asked Autonoetic to slow down. Reading continues on the next sync.",
  http_429: "Gmail asked Autonoetic to slow down. Reading continues on the next sync.",
  daily_limit: "Gmail's daily limit was reached. Reading continues tomorrow.",
  timeout: "Gmail didn't answer in time. Retrying on the next sync.",
};

/** The Gmail part's state as the API reports it. The user's own choices come first. */
export function gmailView(part: GmailPart): GmailView {
  if (part.retained_data === "delete_requested" || part.retained_data === "deleted") {
    return part.messages + part.excluded > 0
      ? { text: "Deleting", tone: "neutral", busy: true, detail: "Removing every message and attachment Autonoetic read, and checking that none is left." }
      : { text: "Deleted from Autonoetic", tone: "neutral", busy: false, detail: "Your Gmail is untouched. Choose labels again to read them afresh." };
  }
  if (part.retained_data === "excluded") {
    return { text: "Excluded", tone: "neutral", busy: false, detail: "What was read is kept, but never used. Choose labels again to use it." };
  }
  if (!part.granted && part.source_id === null) return { text: "Not connected", tone: "neutral", busy: false, detail: null };
  const sync = part.sync;
  if (sync?.state === "reauth_required") {
    return part.granted
      ? { text: "Google access expired", tone: "warning", busy: false, detail: "Reconnect the Google account to continue. What was read is kept." }
      : {
          text: "Gmail access not renewed",
          tone: "warning",
          busy: false,
          detail: "You reconnected Google without allowing Gmail. Allow Gmail again to continue; what was read is kept.",
        };
  }
  if (!part.collecting) {
    return part.source_id === null
      ? { text: "No labels chosen", tone: "neutral", busy: false, detail: "Nothing is read until you choose a label." }
      : { text: "Not collecting", tone: "neutral", busy: false, detail: "No new mail is read. What was read stays usable." };
  }
  if (!sync) return { text: "First sync pending", tone: "neutral", busy: true, detail: null };
  switch (sync.state) {
    case "up_to_date":
      return { text: "Up to date", tone: "good", busy: false, detail: null };
    case "connected":
      return { text: "First sync pending", tone: "neutral", busy: true, detail: null };
    case "syncing":
      return { text: "Syncing", tone: "neutral", busy: true, detail: null };
    case "delayed":
      return {
        text: "Delayed",
        tone: "warning",
        busy: false,
        detail: DELAYS[sync.error_code ?? ""] ?? "Gmail couldn't be read this time. Retrying on the next sync.",
      };
    case "error":
      return sync.error_code === "permission_lost"
        ? {
            text: "Gmail refused access",
            tone: "bad",
            busy: false,
            detail: "Google no longer lets Autonoetic read this mailbox. Reconnect, and allow Gmail when Google asks.",
          }
        : { text: "Sync failed", tone: "bad", busy: false, detail: "Autonoetic tries again at the next sync. If this keeps happening, disconnect and connect again." };
    default:
      return { text: "Status unknown", tone: "neutral", busy: false, detail: null };
  }
}

/** "2 messages in use · 1 excluded · synced 3 minutes ago · next check in 12 minutes". */
export function gmailCounts(part: GmailPart, now: Date = new Date()): string {
  const parts = [`${part.messages} message${part.messages === 1 ? "" : "s"} in use`];
  if (part.excluded > 0) parts.push(`${part.excluded} excluded`);
  const synced = relative(part.sync?.last_success_at, now);
  if (synced) parts.push(`synced ${synced}`);
  const next = relative(part.sync?.next_sync_at, now);
  if (next && part.collecting) parts.push(`next check ${next}`);
  return parts.join(" · ");
}

/**
 * Testing mode: Google ends access 7 days after consent (``reauth_by``); the API says from
 * when to warn (``reauth_warn_from``, a day before). ``null``: no notice to show.
 */
export function reauthNotice(connection: Connection, now: Date = new Date()): { by: Date } | null {
  if (connection.status !== "connected" || !connection.reauth_by || !connection.reauth_warn_from) return null;
  return now >= new Date(connection.reauth_warn_from) ? { by: new Date(connection.reauth_by) } : null;
}

/** The selection a user may save: the recommended label first, then user labels, then system. */
export function orderLabels(labels: GmailLabel[]): GmailLabel[] {
  const rank = (label: GmailLabel) => (label.recommended ? 0 : label.type === "user" ? 1 : 2);
  return [...labels].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name));
}

/** System labels in words. */
export function labelName(label: GmailLabel): string {
  if (label.type !== "system") return label.name;
  return { INBOX: "Inbox", SENT: "Sent", STARRED: "Starred", IMPORTANT: "Important" }[label.label_id] ?? label.name;
}
