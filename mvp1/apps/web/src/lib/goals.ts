import type { components } from "@autonoetic/api-client";

import { api, unwrap } from "@/lib/api";

/** Goals, milestones, checkpoints and the onboarding interview (MVP3 M3-05, M3-09, M3-17). */
export type Goal = components["schemas"]["Goal"];
export type GoalSummary = components["schemas"]["GoalSummaryOut"];
export type GoalDetail = components["schemas"]["GoalDetailOut"];
export type GoalStatus = components["schemas"]["GoalStatus"];
export type GoalCreate = components["schemas"]["GoalCreateIn"];
export type GoalUpdate = components["schemas"]["GoalUpdateIn"];
export type GoalProposal = components["schemas"]["GoalProposalOut"];
export type GoalHistory = components["schemas"]["GoalHistoryOut"];
export type GoalEvidence = components["schemas"]["EvidenceOut"];
export type Milestone = components["schemas"]["GoalMilestone"];
export type MilestoneRow = components["schemas"]["MilestoneOut"];
export type MilestoneIn = components["schemas"]["MilestoneIn"];
export type MilestoneStatus = components["schemas"]["MilestoneStatus"];
export type RejectedMilestone = components["schemas"]["RejectedMilestoneOut"];
export type CheckpointRow = components["schemas"]["CheckpointOut"];
export type CheckpointReport = components["schemas"]["CheckpointReport"];
export type CheckInOption = components["schemas"]["CheckInOption"];
export type Onboarding = components["schemas"]["OnboardingOut"];
export type OnboardingAnswers = components["schemas"]["OnboardingAnswersIn"];
export type WorkTime = components["schemas"]["WorkTime"];

export const goalKeys = {
  all: ["goals"] as const,
  list: ["goals", "list"] as const,
  proposals: ["goals", "proposals"] as const,
  detail: (id: string) => ["goals", "detail", id] as const,
  checkpoints: (goalId?: string) => ["checkpoints", goalId ?? "all"] as const,
  onboarding: ["onboarding"] as const,
};

export function fetchGoals() {
  return unwrap(api().GET("/api/v1/goals", { params: { query: { status: "all" } } }));
}

export function fetchGoal(goalId: string) {
  return unwrap(api().GET("/api/v1/goals/{goal_id}", { params: { path: { goal_id: goalId } } }));
}

export function fetchProposals() {
  return unwrap(api().GET("/api/v1/goals/proposals"));
}

export function fetchCheckpoints(goalId?: string) {
  return unwrap(
    api().GET("/api/v1/checkpoints", {
      params: { query: goalId ? { status: "pending", goal_id: goalId } : { status: "pending" } },
    }),
  );
}

/** Status words and badge tones (wireframe §19a: tones as commitments use them). */
export const GOAL_STATUS: Record<GoalStatus, { text: string; tone: "warning" | "primary" | "neutral" | "good" | "earlier" | "excluded" }> = {
  draft: { text: "Draft", tone: "warning" },
  active: { text: "Active", tone: "primary" },
  paused: { text: "Paused", tone: "neutral" },
  completed: { text: "Completed", tone: "good" },
  changed: { text: "Changed: confirm again", tone: "earlier" },
  abandoned: { text: "Abandoned", tone: "excluded" },
};

export const MILESTONE_STATUS: Record<MilestoneStatus, string> = {
  proposed: "Proposed",
  planned: "Planned",
  in_progress: "In progress",
  done: "Done",
  skipped: "Skipped",
  obsolete: "No longer needed",
};

/** The tab a goal is listed under on the Goals screen. */
export type GoalTab = "active" | "waiting" | "closed";

export function goalTab(status: GoalStatus): GoalTab {
  if (status === "active") return "active";
  if (status === "draft" || status === "changed") return "waiting";
  return "closed";
}

/** The status changes a user can make from the status menu, by current status. Only the user
 * changes a status (REQ-4.13-02); the API refuses anything else. */
export function statusActions(status: GoalStatus): { to: GoalStatus; label: string; destructive?: boolean }[] {
  switch (status) {
    case "active":
      return [
        { to: "paused", label: "Pause" },
        { to: "completed", label: "Mark completed" },
        { to: "changed", label: "Mark changed" },
        { to: "abandoned", label: "Abandon", destructive: true },
      ];
    case "paused":
      return [
        { to: "active", label: "Resume" },
        { to: "completed", label: "Mark completed" },
        { to: "abandoned", label: "Abandon", destructive: true },
      ];
    default:
      return [];
  }
}

export const STATUS_CONFIRM: Partial<Record<GoalStatus, { title: string; text: string }>> = {
  abandoned: {
    title: "Abandon this goal?",
    text: "It stops being planned and you get no more deadline reminders for it. Its history is kept.",
  },
  completed: {
    title: "Mark this goal completed?",
    text: "Autonoetic never completes a goal on its own. It stops being planned; its history is kept.",
  },
  changed: {
    title: "Mark this goal changed?",
    text: "It leaves planning until you confirm it again with its completion condition.",
  },
  paused: { title: "Pause this goal?", text: "It is not planned while paused. Resume it at any time." },
  active: { title: "Resume this goal?", text: "It is planned again from the next plan on." },
};

/** "Due 15 Mar" from a date or date-time, in the browser's zone. Date-only values stay dates. */
export function formatDue(value: string | null | undefined): string | null {
  if (!value) return null;
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value);
  const d = dateOnly ? new Date(`${value}T00:00:00`) : new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
    ...(d.getFullYear() !== new Date().getFullYear() ? { year: "numeric" } : {}),
    ...(dateOnly ? {} : { hour: "2-digit", minute: "2-digit" }),
  }).format(d);
}

/** A due chip's tone: past is a conflict, within two days needs attention, otherwise neutral. */
export function dueTone(value: string | null | undefined, overdue: boolean, now: number = Date.now()): "bad" | "warning" | "neutral" {
  if (overdue) return "bad";
  if (!value) return "neutral";
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value);
  const at = (dateOnly ? new Date(`${value}T23:59:59`) : new Date(value)).getTime();
  if (Number.isNaN(at)) return "neutral";
  if (at - now <= 2 * 24 * 3600 * 1000) return "warning";
  return "neutral";
}

/** Hours of open work: the estimates of milestones not yet done, skipped or obsolete. */
export function hoursNeeded(milestones: readonly MilestoneRow[]): number {
  return milestones
    .filter((m) => ["planned", "in_progress"].includes(m.milestone.status ?? "planned"))
    .reduce((sum, m) => sum + (m.milestone.estimate_hours ?? 0), 0);
}

export function hoursText(hours: number): string {
  const rounded = Math.round(hours * 10) / 10;
  return `${rounded} h`;
}

/** Who changed something, for history lines. */
export const ACTOR_TEXT: Record<GoalHistory["actor"], string> = {
  user: "by you",
  agent: "suggested by Autonoetic",
  provider_verified: "checked with the provider",
  system: "by Autonoetic",
};

const EVENT_TEXT: Record<string, string> = {
  created: "Goal added",
  status_changed: "Status changed",
  target_changed: "Due date changed",
  condition_changed: "Completion condition changed",
  condition_confirmed: "Goal and completion condition confirmed",
  details_changed: "Details changed",
  evidence_added: "Source linked",
  evidence_removed: "Source removed",
  milestone_added: "Milestone added",
  milestone_changed: "Milestone changed",
  milestone_removed: "Milestone removed",
  checkpoint_reported: "Progress reported",
  checkin_answered: "Check-in answered",
};

function plain(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  if (typeof value === "string") {
    if (value in GOAL_STATUS) return GOAL_STATUS[value as GoalStatus].text;
    if (/^\d{4}-\d{2}-\d{2}/.test(value)) return formatDue(value);
    return value;
  }
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return null;
}

/** A history line: the event in words and, for a single changed field, old → new. */
export function historyText(h: Pick<GoalHistory, "event" | "before" | "after">): { title: string; before: string | null; after: string | null } {
  const title = EVENT_TEXT[h.event] ?? h.event.replaceAll("_", " ");
  const keys = new Set([...Object.keys(h.before ?? {}), ...Object.keys(h.after ?? {})]);
  if (keys.size !== 1) return { title, before: null, after: null };
  const [key] = [...keys] as [string];
  return { title, before: plain(h.before?.[key]), after: plain(h.after?.[key]) };
}

export const REPORT_TEXT: Record<CheckpointReport, string> = {
  done: "Done",
  partly: "Partly",
  not_done: "Not done",
  skip: "Skip",
};

export const CHECKIN_TEXT: Record<CheckInOption, string> = {
  recommit: "Keep going: plan it again",
  adjust: "Change it",
  archive: "Archive",
};

/** The work-time words the API and the interview use. */
export const WORK_TIME_TEXT: Record<WorkTime, string> = {
  morning: "Mornings",
  afternoon: "Afternoons",
  evening: "Evenings",
};

/** The cited source names of a goal, deduplicated by document. */
export function sourceDocuments(evidence: readonly GoalEvidence[]): { id: string; title: string }[] {
  const seen = new Map<string, string>();
  for (const e of evidence) if (!seen.has(e.document_id)) seen.set(e.document_id, e.document_title);
  return [...seen].map(([id, title]) => ({ id, title }));
}

/**
 * Goals that rest only on one document (M3-05): deleting that document deletes them. A goal in
 * the user's own words (created by them or through the interview) is theirs and stays.
 */
export function goalsRestingOn(documentId: string, goals: readonly GoalDetail[]): GoalDetail[] {
  return goals.filter((g) => {
    if (g.goal.origin !== "extraction_confirmed") return false;
    const docs = sourceDocuments(g.evidence);
    return docs.length > 0 && docs.every((d) => d.id === documentId);
  });
}
