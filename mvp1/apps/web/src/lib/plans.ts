import type { components } from "@autonoetic/api-client";

import { api, unwrap } from "@/lib/api";

/** Plan proposals from the Planning Agent (MVP3 M3-08) as the Plans screen shows them. */
// As the client returns them: its response types read tuples (`horizon`) as arrays.
export type Plan = Awaited<ReturnType<typeof fetchPlans>>[number];
export type PlanProposal = Plan["plan"];
export type PlanSession = NonNullable<PlanProposal["sessions"]>[number];
export type PlanSessionDetail = Plan["details"][number];
export type PlanRun = Omit<components["schemas"]["PlanRunOut"], "plan"> & { plan: Plan | null };
export type PlanWhyNot = components["schemas"]["PlanWhyNotOut"];
export type PlanConflict = components["schemas"]["PlanConflict"];
export type InfeasibleMilestone = components["schemas"]["InfeasibleMilestone"];
export type ResolutionOption = components["schemas"]["ResolutionOption"];
export type PlanStatus = components["schemas"]["PlanStatus"];
export type PlanTrigger = components["schemas"]["PlanTrigger"];

export const planKeys = {
  all: ["plans"] as const,
  list: ["plans", "list"] as const,
  lastRun: ["plans", "last-run"] as const,
  whyNot: (planId: string) => ["plans", "why-not", planId] as const,
};

export function fetchPlans() {
  return unwrap(api().GET("/api/v1/plans"));
}

/** The plan to show: the newest one (the API lists newest first). */
export function currentPlan(plans: readonly Plan[]): Plan | null {
  return plans[0] ?? null;
}

/** "Made … · weekly plan": why the plan was made (REQ-4.13-05). */
export const TRIGGER_TEXT: Record<PlanTrigger, string> = {
  weekly_window: "weekly plan",
  daily_check: "daily check",
  deadline_changed: "a due date changed",
  goal_stalled: "a goal had no progress",
  missing_milestone: "a goal had no next step",
  schedule_conflict: "your calendar changed",
  free_time: "new free time",
  user_request: "you asked to plan your week",
  evidence_changed: "something the plan relied on changed",
};

export const PLAN_STATUS: Record<PlanStatus, { text: string; tone: "primary" | "good" | "warning" | "neutral" | "excluded" }> = {
  proposed: { text: "Proposed", tone: "primary" },
  accepted: { text: "Accepted", tone: "good" },
  partially_accepted: { text: "Partly accepted", tone: "good" },
  rejected: { text: "Rejected", tone: "excluded" },
  superseded: { text: "Out of date", tone: "warning" },
  expired: { text: "Expired", tone: "warning" },
};

export const SESSION_STATUS: Record<NonNullable<PlanSession["status"]>, { text: string; tone: "primary" | "good" | "excluded" | "warning" | "neutral" }> = {
  proposed: { text: "Proposed", tone: "primary" },
  scheduled: { text: "Accepted", tone: "good" },
  rejected: { text: "Rejected", tone: "excluded" },
  done: { text: "Done", tone: "good" },
  missed: { text: "Missed", tone: "warning" },
  cancelled: { text: "Cancelled", tone: "neutral" },
};

/** The options for a session that cannot fit or goals that compete (REQ-4.13-10, -15). Each
 * opens the goal, so the user makes the change (BR-02). */
export const RESOLUTION_TEXT: Record<ResolutionOption, string> = {
  extend: "Move the due date",
  reduce_scope: "Reduce the scope",
  defer_other: "Put another goal later",
  move_session: "Move a session",
};

/** What a finished "Plan my week" run means, in words. */
export function runText(run: Pick<PlanRun, "status" | "termination_reason" | "plan">): string | null {
  if (run.plan) return null;
  switch (run.termination_reason) {
    case "NO_ACTIVE_GOAL":
      return "There is nothing to plan: add and confirm a goal first.";
    case "PLAN_SUPERSEDED":
      return "A newer plan replaced this one.";
    default:
      if (run.status === "failed") return "Planning didn't finish. Try again.";
      return "No plan was made this time.";
  }
}

/** Sessions grouped by local day, in time order. */
export function sessionsByDay(sessions: readonly PlanSession[]): { key: string; label: string; sessions: PlanSession[] }[] {
  const sorted = [...sessions].sort((a, b) => a.start.localeCompare(b.start));
  const days: { key: string; label: string; sessions: PlanSession[] }[] = [];
  for (const s of sorted) {
    const d = new Date(s.start);
    const key = d.toDateString();
    const last = days.at(-1);
    if (last?.key === key) last.sessions.push(s);
    else
      days.push({
        key,
        label: new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long" }).format(d),
        sessions: [s],
      });
  }
  return days;
}

const time = (iso: string) => new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" }).format(new Date(iso));

/** "20:00–21:30" */
export function timeRange(start: string, end: string): string {
  return `${time(start)}–${time(end)}`;
}

/** "Mon 1 Mar, 20:00–21:30" */
export function slotText(start: string, end: string): string {
  const day = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" }).format(new Date(start));
  return `${day}, ${timeRange(start, end)}`;
}

export function hoursBetween(start: string, end: string): number {
  return (new Date(end).getTime() - new Date(start).getTime()) / 3_600_000;
}

/** A date-time as the value of `<input type="datetime-local">`, in the browser's zone. */
export function toLocalInput(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** The value of a `datetime-local` input as an ISO date-time with the browser's offset. */
export function fromLocalInput(value: string): string {
  return new Date(value).toISOString();
}

/** Total hours of the sessions still open for a decision. */
export function undecided(plan: Plan): PlanSession[] {
  return (plan.plan.sessions ?? []).filter((s) => !s.decision && (s.status ?? "proposed") === "proposed");
}

/** A plan can still be decided while it is proposed and not past its confirmation time. */
export function isOpen(plan: Plan, now: number = Date.now()): boolean {
  return (plan.plan.status ?? "proposed") === "proposed" && new Date(plan.expires_at).getTime() > now;
}
