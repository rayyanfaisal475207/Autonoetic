import type { Source, SourcePurpose } from "@/lib/api";

/** Display text for the backend's purposes. The API decides what is allowed and eligible. */
export const PURPOSES: readonly { id: SourcePurpose; label: string; description: string }[] = [
  { id: "chat", label: "Chat", description: "Answer your questions with citations" },
  { id: "proactive", label: "Suggestions", description: "Reminders and suggestion cards" },
  { id: "planning", label: "Planning", description: "Briefs and plans" },
  { id: "actions", label: "Actions", description: "Confirmed actions (not available yet: Autonoetic takes no actions for you)" },
  { id: "research_export", label: "Research export", description: "Anonymised evaluation data" },
];

export const SOURCE_TYPES: Record<string, string> = {
  upload: "Uploaded documents",
  gcal_calendar: "Google Calendar",
  gtasks_list: "Google Tasks",
  contacts: "Google Contacts",
  github_repo: "GitHub repository",
};

const BLOCKED: Record<string, string> = {
  permission_lost: "access was lost at the provider",
  excluded: "you excluded this source's data",
  deleting: "the source is being deleted",
  consent_withdrawn: "you withdrew consent for this source",
  sensitivity: "it is marked too sensitive to use",
};

/**
 * Why a purpose is not usable, for display only. The ``eligible`` map from the API is the
 * decision; this only explains the most likely cause using fields the API returned.
 */
export function notUsableReason(source: Source, purpose: SourcePurpose): string {
  if (source.retrieval_blocked_reason !== "none") {
    return BLOCKED[source.retrieval_blocked_reason] ?? "the source is blocked";
  }
  if (source.retained_data_policy !== "usable") return "its data is not usable";
  if (!source.permissions[purpose]) return "you haven't allowed it";
  return "a consent for this source is not active";
}

export function connectionLabel(status: string): { text: string; tone: "good" | "warning" | "bad" | "neutral" } {
  switch (status) {
    case "connected":
      return { text: "Connected", tone: "good" };
    case "reauth_required":
      return { text: "Reconnect needed", tone: "warning" };
    case "paused":
      return { text: "Paused", tone: "neutral" };
    case "disconnected":
      return { text: "Not collecting", tone: "neutral" };
    default:
      return { text: "Status unknown", tone: "neutral" };
  }
}
