import type { components } from "@autonoetic/api-client";

import type { MemoryState } from "@/components/memory-ui/state-badge";
import { api, unwrap } from "@/lib/api";

/** Behaviour observations (MVP3 M3-07; REQ-4.14-01 to -11) as the Observations screen shows them. */
export type ObservationRow = components["schemas"]["ObservationOut"];
export type ObservationDetail = components["schemas"]["ObservationDetailOut"];
export type Observation = components["schemas"]["Observation"];
export type ObservationType = components["schemas"]["ObservationType"];
export type ObservationStatus = components["schemas"]["ObservationStatus"];
export type Suppression = components["schemas"]["SuppressionOut"];
export type Preference = components["schemas"]["PreferenceOut"];
export type ActivityType = components["schemas"]["ActivityType"];

export const observationKeys = {
  all: ["observations"] as const,
  list: ["observations", "list"] as const,
  detail: (id: string) => ["observations", "detail", id] as const,
  suppressions: ["observations", "suppressions"] as const,
  preferences: ["observations", "preferences"] as const,
};

export function fetchObservations() {
  return unwrap(api().GET("/api/v1/observations", { params: { query: { status: "all" } } }));
}

/** State names (wireframe §22): one StateBadge for each, always with its word. */
export const OBSERVATION_STATE: Record<ObservationStatus, { text: string; state: MemoryState }> = {
  candidate: { text: "Not enough yet", state: "possible" },
  active: { text: "Active", state: "current" },
  weakening: { text: "Getting weaker", state: "possible" },
  stale: { text: "Getting old", state: "earlier" },
  expired: { text: "Expired", state: "earlier" },
  user_corrected: { text: "Corrected by you", state: "current" },
  deleted: { text: "Deleted", state: "excluded" },
};

export function observationState(row: Pick<ObservationRow, "observation" | "suppressed">): { text: string; state: MemoryState } {
  if (row.suppressed) return { text: "Stopped", state: "excluded" };
  return OBSERVATION_STATE[row.observation.status ?? "candidate"];
}

/** Listed under "In use" when planning and timing may use it (REQ-4.14-05). */
export function inUse(row: Pick<ObservationRow, "usable_for_scheduling" | "suppressed">): boolean {
  return row.usable_for_scheduling && !row.suppressed;
}

/** The plain names of the confidence parts (wireframe §22; proposed, not in SRS). */
export const CONFIDENCE_PARTS: { key: keyof Observation["confidence_components"]; label: string }[] = [
  { key: "support", label: "Enough examples" },
  { key: "consistency", label: "Same pattern each week" },
  { key: "recency", label: "How recent" },
];

/** The threshold at which an observation is used (REQ-4.14-05, SRS value). */
export const ACTIVE_AT = 0.5;

/** The source an activity came from, in words. */
export function activitySource(type: ActivityType): string {
  const [kind] = type.split(".");
  switch (kind) {
    case "calendar":
      return "Calendar";
    case "task":
      return "Google Tasks";
    case "doc":
      return "Documents";
    case "mail":
      return "Gmail";
    case "code":
      return "GitHub";
    case "app":
      return "Autonoetic";
    default:
      return "Browser";
  }
}

const ACTIVITY_TEXT: Partial<Record<ActivityType, string>> = {
  "task.completed": "tasks completed",
  "task.created": "tasks added",
  "doc.revised": "document edits",
  "calendar.event_elapsed": "calendar events",
  "code.commit_pushed": "commits pushed",
  "code.pr_merged": "pull requests merged",
  "code.issue_closed": "issues closed",
  "app.checkpoint_reported": "progress reports",
  "app.work_session_reported": "work sessions you reported",
};

export function activityText(type: ActivityType): string {
  return ACTIVITY_TEXT[type] ?? type.split(".")[1]!.replaceAll("_", " ");
}

/** What a correction asks for, per observation type (M3-07: three types can be corrected). */
export type Correction =
  | { kind: "part_of_day"; label: string }
  | { kind: "sessions_per_week"; label: string }
  | { kind: "lead_days"; label: string };

export function correctionFor(type: ObservationType): Correction | null {
  switch (type) {
    case "preferred_work_window":
      return { kind: "part_of_day", label: "When do you prefer to work?" };
    case "recurring_project_sessions":
      return { kind: "sessions_per_week", label: "How many sessions a week?" };
    case "task_completion_pattern":
      return { kind: "lead_days", label: "How many days before the due date do you usually finish?" };
    default:
      return null;
  }
}

export const PART_OF_DAY = [
  { value: "morning", label: "Mornings" },
  { value: "afternoon", label: "Afternoons" },
  { value: "evening", label: "Evenings" },
  { value: "night", label: "Nights" },
] as const;

/** A stated preference in words: "You prefer mornings". */
export function preferenceText(p: Pick<Preference, "value">): string {
  const v = p.value;
  if (typeof v.part_of_day === "string") {
    const part = PART_OF_DAY.find((x) => x.value === v.part_of_day)?.label.toLowerCase() ?? v.part_of_day;
    return `You prefer ${part}`;
  }
  if (typeof v.sessions_per_week === "number") return `You prefer ${v.sessions_per_week} sessions a week`;
  if (typeof v.lead_days === "number") return `You usually finish ${v.lead_days} days before the due date`;
  return "Your stated preference";
}

/** What is never collected or guessed (REQ-4.14-08 to -10; SAFE-05). */
export const NEVER_COLLECTED = [
  "Keystrokes, your screen, microphone or camera",
  "Other apps and private browsing",
  "Health, mood, religion, politics, sexuality or ethnicity",
  "Anything about other people",
] as const;
