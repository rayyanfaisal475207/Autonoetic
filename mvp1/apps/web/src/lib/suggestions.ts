import type { CurrentSuggestion, Suggestion } from "@/lib/api";

/** Why there is no card, in words (the API's reason codes). */
export function noCardText(reason: CurrentSuggestion["reason"]): string {
  switch (reason) {
    case "off":
      return "Suggestions are off. You can turn them on in Settings.";
    case "budget":
      return "You've already had this session's suggestion.";
    case "duplicate":
      return "Nothing new since your last suggestion.";
    case "low_score":
      return "Nothing is worth interrupting you for right now.";
    case "authorization":
      return "What's due comes from sources you haven't allowed for suggestions.";
    case "freshness":
      return "What's due may be out of date, so it isn't suggested.";
    case "conflict":
      return "Your sources disagree about what's due, so it isn't suggested. Check Memory.";
    case "unresolved":
      return "What was due is already done or waiting for your decision.";
    case "blocked":
      return "You asked not to be reminded about this for now.";
    case "changed":
      return "What was due changed before it could be suggested.";
    case "timing":
      return "Something is coming up, but now isn't a good time. It will be suggested later.";
    case "nothing_due":
    case "shown":
    default:
      return "Nothing needs your attention right now.";
  }
}

export const RULE_TEXT: Record<Suggestion["rule"], string> = {
  meeting_prep_due: "Meeting preparation",
  deadline_at_risk: "Deadline",
  commitment_due: "Commitment",
  deadline_changed: "Changed deadline",
  contradiction_detected: "Sources disagree",
  goal_stalled: "Goal",
  missing_milestone: "Milestone",
  schedule_conflict: "Schedule clash",
  catchup_due: "Catch-up",
};

/** The card's three largest score components, for its "Why this suggestion" line. */
export function topReasons(why: Suggestion["why"] | undefined): string[] {
  return (why?.components ?? [])
    .filter((c) => c.contribution > 0)
    .slice(0, 3)
    .map((c) => c.label);
}

export const DISMISS_REASONS = [
  { id: "not_relevant", label: "Not relevant" },
  { id: "wrong_time", label: "Wrong time" },
  { id: "wrong_facts", label: "Wrong facts" },
  { id: "too_many", label: "Too many suggestions" },
] as const;
export type DismissReason = (typeof DISMISS_REASONS)[number]["id"];

export function statusText(s: Pick<Suggestion, "status" | "status_reason">): {
  text: string;
  tone: "neutral" | "good" | "warning";
} {
  switch (s.status) {
    case "accepted":
      return { text: "Acted on", tone: "good" };
    case "rejected":
      return { text: "Not useful", tone: "neutral" };
    case "snoozed":
      return { text: "Not now", tone: "neutral" };
    case "dismissed":
      return { text: "Don't suggest this", tone: "neutral" };
    case "withdrawn":
      return { text: "Withdrawn", tone: "warning" };
    case "expired":
      return { text: "Expired", tone: "neutral" };
    case "shown":
    default:
      return { text: "Shown", tone: "neutral" };
  }
}

export const MODE_TEXT: Record<string, string> = {
  off: "Off",
  minimal: "Minimal: only what is due within a day",
  balanced: "Balanced: at most one suggestion per session",
  high: "High",
};
