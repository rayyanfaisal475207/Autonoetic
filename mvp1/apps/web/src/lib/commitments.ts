import { api, type CommitmentState, type CommitmentView, unwrap } from "@/lib/api";

export type CommitmentFilter = "all" | CommitmentState;
export type StatusFilter = "open" | "done" | "cancelled" | "all";

export const VIEW_OPTIONS: readonly { value: CommitmentFilter; label: string }[] = [
  { value: "all", label: "Everyone's" },
  { value: "mine", label: "Mine" },
  { value: "awaiting_others", label: "Awaiting others" },
  { value: "owner_unclear", label: "Owner unclear" },
  { value: "not_mine", label: "Not mine" },
];

export const STATUS_OPTIONS: readonly { value: StatusFilter; label: string }[] = [
  { value: "open", label: "Open" },
  { value: "done", label: "Done" },
  { value: "cancelled", label: "Cancelled" },
  { value: "all", label: "Any status" },
];

/** The state as a badge, in words (never only a colour). */
export const STATE_TEXT: Record<CommitmentState, string> = {
  owner_unclear: "Owner unclear",
  mine: "Yours",
  awaiting_others: "Awaiting others",
  not_mine: "Not mine",
};

/** "Sara (from vendor.eml)", "You (you confirmed)", "Owner unclear". */
export function ownerText(c: CommitmentView): string {
  if (c.state === "owner_unclear" || c.state === "not_mine" || !c.owner) {
    return c.state === "not_mine" ? "Not yours; owner unknown" : "Owner unclear";
  }
  const who = c.owner.is_self ? "You" : c.owner.name;
  if (c.owner_confirmed) return `${who} (you confirmed)`;
  const from = c.evidence[0]?.document_title;
  return from ? `${who} (from ${from})` : who;
}

/** en-GB writes "Thu, 8 Jan 2026": the wireframe has no comma after the weekday. */
const noWeekdayComma = (text: string) => text.replace(/^(\p{L}+),/u, "$1");

/** "due Thu 8 Jan 2026", "due Thu 8 Jan 2026, 17:00" or "no date". */
export function dueText(c: Pick<CommitmentView, "due_at" | "due_date">, timeZone?: string): string {
  if (c.due_at) {
    const when = new Intl.DateTimeFormat("en-GB", {
      weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone,
    }).format(new Date(c.due_at));
    return `due ${noWeekdayComma(when)}`;
  }
  if (c.due_date) {
    // A date with no time: shown as the calendar day it names, whatever the browser's zone.
    const [y, m, d] = c.due_date.split("-").map(Number);
    const when = new Intl.DateTimeFormat("en-GB", {
      weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
    }).format(new Date(Date.UTC(y!, m! - 1, d!)));
    return `due ${noWeekdayComma(when)}`;
  }
  return "no date";
}

/** The people offered in "Who owns this?": the user as "Me", first. */
export function ownerChoices(c: CommitmentView): { id: string; label: string; isSelf: boolean }[] {
  return c.owner_choices.map((e) => ({ id: e.id, label: e.is_self ? "Me" : e.name, isSelf: e.is_self }));
}

export async function fetchCommitments(view: CommitmentFilter, status: StatusFilter) {
  return unwrap(api().GET("/api/v1/commitments", { params: { query: { view, status } } }));
}

const ifMatch = (c: CommitmentView) => ({ "if-match": `"${c.row_version}"` });

export async function confirmOwner(
  c: CommitmentView,
  body: { owner_entity_id?: string | null; owner_is_me?: boolean; due?: string | null },
) {
  return unwrap(
    api().POST("/api/v1/commitments/{commitment_id}/confirm", {
      params: { path: { commitment_id: c.id }, header: ifMatch(c) },
      body,
    }),
  );
}

export async function markNotMine(c: CommitmentView, ownerEntityId?: string) {
  return unwrap(
    api().POST("/api/v1/commitments/{commitment_id}/not-mine", {
      params: { path: { commitment_id: c.id }, header: ifMatch(c) },
      body: ownerEntityId ? { owner_entity_id: ownerEntityId } : {},
    }),
  );
}

export async function setStatus(c: CommitmentView, status: "open" | "done" | "cancelled") {
  return unwrap(
    api().PATCH("/api/v1/commitments/{commitment_id}", {
      params: { path: { commitment_id: c.id }, header: ifMatch(c) },
      body: { status },
    }),
  );
}

/** Link it to a goal (MVP3 M3-18); `null` clears the link. A task linked here settles it when done. */
export async function linkCommitment(c: CommitmentView, links: { goal_id?: string | null; task_id?: string | null }) {
  return unwrap(
    api().PUT("/api/v1/commitments/{commitment_id}/links", {
      params: { path: { commitment_id: c.id }, header: ifMatch(c) },
      body: {
        goal_id: links.goal_id ?? null,
        project_entity_id: c.project_entity_id ?? null,
        task_id: links.task_id === undefined ? (c.task_id ?? null) : links.task_id,
      },
    }),
  );
}

/** The user's Delete: no longer listed, briefed or reminded of. */
export async function deleteCommitment(c: CommitmentView) {
  await unwrap(
    api().DELETE("/api/v1/commitments/{commitment_id}", {
      params: { path: { commitment_id: c.id }, header: ifMatch(c) },
    }),
  );
}

/** The goals a commitment can be linked to: the user's active ones. */
export async function fetchLinkableGoals(): Promise<{ id: string; title: string }[]> {
  const goals = await unwrap(api().GET("/api/v1/goals", { params: { query: { status: "active" } } }));
  return goals.map((g) => ({ id: g.goal.goal_id, title: g.goal.title }));
}

/** What a closed status rests on, in words (REQ-4.19-04: status from evidence). */
export function statusEvidenceText(c: Pick<CommitmentView, "status" | "status_evidence">): string | null {
  if (c.status === "open") return null;
  switch (c.status_evidence) {
    case "task_completed":
      return "Done because its linked task was completed.";
    case "reply_sent":
      return "Done because you replied in that email thread.";
    case "user_mark":
      return c.status === "done" ? "You marked it done." : "You cancelled it.";
    default:
      return null;
  }
}
