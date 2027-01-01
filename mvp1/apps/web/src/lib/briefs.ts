import type { components } from "@autonoetic/api-client";

import { api, ApiError, unwrap } from "@/lib/api";

export type BriefOut = components["schemas"]["BriefOut"];
export type BriefSummary = components["schemas"]["BriefSummary"];
export type MeetingBrief = components["schemas"]["MeetingBrief"];
export type BriefCitation = components["schemas"]["BriefCitationOut"];
export type MissingAccess = components["schemas"]["MissingAccess"];
export type BriefFeedbackIn = components["schemas"]["BriefFeedbackIn"];
export type BriefQuestion = components["schemas"]["BriefQuestion"];

export const briefKeys = {
  all: ["briefs"] as const,
  one: (id: string) => ["briefs", id] as const,
};

/** The sections a user can rate, in the order the brief shows them (wireframes §14). */
export const RATED_SECTIONS: readonly { key: string; label: string }[] = [
  { key: "meeting_purpose", label: "Purpose" },
  { key: "participants", label: "Participants" },
  { key: "project_state", label: "Project state" },
  { key: "changes_since_last", label: "Changes" },
  { key: "commitments", label: "Commitments" },
  { key: "deadlines", label: "Deadlines" },
  { key: "documents_to_review", label: "Documents to review" },
  { key: "talking_points", label: "Talking points" },
  { key: "questions", label: "Questions" },
];

/** The brief's status in words (never only a colour). */
export const STATUS_TEXT: Record<string, string> = {
  generated: "Generated",
  viewed: "Viewed",
  outdated: "Outdated",
};

const SOURCE_NAME: Record<string, string> = {
  calendar: "Google Calendar",
  upload: "Uploads",
  google_drive: "Google Drive",
  gmail: "Gmail",
};

const REASON_TEXT: Record<string, string> = {
  not_connected: "not connected",
  disconnected: "disconnected",
  not_selected: "not selected",
  excluded: "stopped and excluded",
  not_allowed: "not allowed for meeting preparation",
  unavailable: "needs reconnecting",
};

/** 'Gmail label "Vendors" — not selected: emails with this label not considered'. */
export function missingText(m: MissingAccess): string {
  const what =
    m.detail && m.reason === "not_selected"
      ? m.detail
      : (SOURCE_NAME[m.source_type] ?? m.source_type);
  const named = m.detail && m.reason !== "not_selected" ? ` (${m.detail})` : "";
  return `${what}${named} — ${REASON_TEXT[m.reason] ?? m.reason}: ${m.effect}`;
}

/** Why an outdated brief was retired, as the banner says it. */
export function outdatedText(reason: string | null | undefined): string {
  switch (reason) {
    case "regenerated":
      return "A newer brief replaced this one.";
    case "new_version":
      return "A newer version of a document it cites arrived. This brief is outdated.";
    case "new_evidence":
      return "New information about this meeting arrived. This brief is outdated.";
    case "corrected":
      return "You corrected something this brief cites. This brief is outdated.";
    case "undone":
      return "A correction this brief cites was undone. This brief is outdated.";
    case "superseded":
      return "A value this brief cites was replaced by newer evidence. This brief is outdated.";
    case "deleted":
    case "evidence_deleted":
      return "Something this brief cited was deleted. This brief is outdated.";
    case "evidence_unavailable":
      return "Some of its sources may no longer be used. This brief is outdated.";
    default:
      return "This brief is outdated.";
  }
}

/** The notice for how the brief was made (REQ-4.12-10, REQ-4.12-12), or null for the model. */
export function modeText(mode: string): string | null {
  switch (mode) {
    case "minimal":
      return "Not enough to prepare a full brief: no project state or documents found. The questions below say what is missing.";
    case "template":
      // The brief_shell template (config/models/template-replies-v1.json, REQ-4.22-06).
      return "The model couldn't write this brief, so no AI text was written for it. It shows only what your records say, each point with its source.";
    case "structured_only":
      return "Built from your records only: the model's text didn't match its sources, so it was left out.";
    default:
      return null;
  }
}

/** A citation chip's source name: calendar events carry no document title. */
export function citationLabel(c: BriefCitation | undefined): string {
  if (!c) return "Source";
  if (c.kind === "calendar_event") return "Calendar event";
  return c.history ? `${c.label} (earlier value)` : c.label;
}

/** Each cited evidence ID with its chip number, in the order the brief first cites it. */
export function citationNumbers(brief: MeetingBrief): Map<string, number> {
  const order = new Map<string, number>();
  const add = (ids: readonly string[] | undefined) => {
    for (const id of ids ?? [])
      if (!order.has(id)) order.set(id, order.size + 1);
  };
  add(brief.meeting_purpose?.evidence_ids);
  for (const p of brief.participants ?? []) add(p.evidence_ids);
  add(brief.project_state?.evidence_ids);
  for (const m of brief.project_state?.milestones ?? []) add(m.evidence_ids);
  for (const c of brief.changes_since_last ?? []) add(c.evidence_ids);
  for (const c of brief.commitments ?? []) add(c.evidence_ids);
  for (const d of brief.deadlines ?? []) add(d.evidence_ids);
  for (const d of brief.documents_to_review ?? []) add(d.evidence_ids);
  for (const t of brief.talking_points ?? []) add(t.evidence_ids);
  for (const q of brief.questions ?? []) add(q.evidence_ids);
  add(brief.narrative?.evidence_ids);
  return order;
}

/** "Tue 6 Jan 2026, 14:00" in the user's zone. */
export function whenText(
  iso: string | null | undefined,
  timeZone?: string,
): string | null {
  if (!iso) return null;
  return new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone,
  })
    .format(new Date(iso))
    .replace(/^(\p{L}+),/u, "$1");
}

/** A due value as written: a date ("2026-01-12") or a moment. */
export function dueText(
  due: string | null | undefined,
  timeZone?: string,
): string {
  if (!due) return "no date";
  if (/^\d{4}-\d{2}-\d{2}$/.test(due)) {
    const [y, m, d] = due.split("-").map(Number);
    return new Intl.DateTimeFormat("en-GB", {
      weekday: "short",
      day: "numeric",
      month: "short",
      year: "numeric",
      timeZone: "UTC",
    })
      .format(new Date(Date.UTC(y!, m! - 1, d!)))
      .replace(/^(\p{L}+),/u, "$1");
  }
  return whenText(due, timeZone) ?? due;
}

/** Why "Prepare me" failed, in a sentence. */
export function prepareError(error: unknown): string | null {
  if (error instanceof ApiError && error.status === 409) {
    return "No source may be used for meeting preparation. Allow one in Sources, then try again.";
  }
  if (error instanceof ApiError && error.status === 404)
    return "That meeting or project is no longer available.";
  return null;
}

export async function fetchBriefs(): Promise<BriefSummary[]> {
  return unwrap(api().GET("/api/v1/briefs"));
}

export async function fetchBrief(id: string): Promise<BriefOut> {
  return unwrap(
    api().GET("/api/v1/briefs/{brief_id}", {
      params: { path: { brief_id: id } },
    }),
  );
}

export async function prepareBrief(body: {
  event_id?: string | null;
  project_id?: string | null;
}): Promise<BriefOut> {
  return unwrap(api().POST("/api/v1/briefs", { body }));
}

export async function sendBriefFeedback(id: string, body: BriefFeedbackIn) {
  return unwrap(
    api().POST("/api/v1/briefs/{brief_id}/feedback", {
      params: { path: { brief_id: id } },
      body,
    }),
  );
}
