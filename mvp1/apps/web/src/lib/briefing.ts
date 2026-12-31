import type { components } from "@autonoetic/api-client";

import { api, ApiError, unwrap } from "@/lib/api";

export type Briefing = components["schemas"]["BriefingOut"];
export type BriefingItem = components["schemas"]["BriefingItem"];
export type BriefingCitation = components["schemas"]["BriefingCitation"];
export type BriefingSettings = components["schemas"]["BriefingSettingsOut"];

export const briefingKeys = {
  latest: ["briefing", "latest"] as const,
  settings: ["briefing", "settings"] as const,
};

/** The sections in the order the briefing shows them (REQ-4.19-01). */
export const BRIEFING_SECTIONS: readonly { key: keyof Briefing & string; label: string; empty: string }[] = [
  { key: "focus", label: "Focus", empty: "No goal to focus on yet." },
  { key: "schedule", label: "Schedule", empty: "Nothing on your calendar today." },
  { key: "priorities", label: "Priorities", empty: "No active goals." },
  { key: "deadlines", label: "Deadlines", empty: "Nothing due in the next few days." },
  { key: "commitments", label: "Commitments", empty: "No open commitments." },
  { key: "conflicts", label: "Conflicts", empty: "Nothing conflicting." },
];

const CITATION_TEXT: Record<string, string> = {
  calendar_event: "Calendar event",
  goal: "Goal",
  milestone: "Milestone",
  task: "Task",
  commitment: "Commitment",
  conflict: "Conflict",
  evidence: "Source",
};

/** Where a citation leads, if anywhere: the screen that shows that kind of record. */
export function citationHref(c: BriefingCitation): string | null {
  switch (c.kind) {
    case "calendar_event":
      return "/calendar";
    case "commitment":
      return "/commitments";
    case "conflict":
      return "/conflicts";
    case "evidence":
      return "/documents";
    default:
      return null;
  }
}

export function citationText(c: BriefingCitation): string {
  return CITATION_TEXT[c.kind] ?? "Record";
}

/** The latest briefing, or null when there is none yet. */
export async function fetchBriefing(): Promise<Briefing | null> {
  try {
    return await unwrap(api().GET("/api/v1/briefing"));
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

export async function briefMeNow(): Promise<Briefing> {
  return unwrap(api().POST("/api/v1/briefing"));
}

export async function fetchBriefingSettings(): Promise<BriefingSettings> {
  return unwrap(api().GET("/api/v1/briefing/settings"));
}

export async function saveBriefingSettings(body: { local_time?: string; enabled?: boolean }): Promise<BriefingSettings> {
  return unwrap(
    api().PUT("/api/v1/briefing/settings", { body }),
  );
}

/** "Thursday 8 January 2026" for the briefing's local date. */
export function dayText(localDate: string): string {
  const [y, m, d] = localDate.split("-").map(Number);
  const text = new Intl.DateTimeFormat("en-GB", {
    weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
  }).format(new Date(Date.UTC(y!, m! - 1, d!)));
  return text.replace(/^(\p{L}+),/u, "$1"); // no comma after the weekday, whatever the ICU
}
