import type { Fact, FactVersion } from "@/lib/api";

const PREDICATE: Record<string, string> = {
  has_deadline: "deadline",
  due_date: "due date",
  event_time: "time",
  event_location: "place",
  assessment_weight: "weight",
  supervised_by: "supervisor or lead",
  member_of: "member of",
  works_on: "works on",
  email_of: "email",
  handle_of: "handle",
  project_status: "status",
  milestone_status: "milestone status",
  prefers_format: "preferred format",
  prefers_notification_style: "notification preference",
  course_code: "course code",
  project_title: "title",
  topic_of: "detail",
  url_of: "web address",
  duration_of: "duration",
};

/** "CS-401 midterm · time" */
export function factTitle(fact: Pick<Fact, "subject" | "qualifier" | "predicate">): string {
  const about = [fact.subject.name, fact.qualifier].filter(Boolean).join(" ");
  return `${about} · ${PREDICATE[fact.predicate] ?? fact.predicate.replace(/_/g, " ")}`;
}

const AUTHORITY: Record<string, string> = {
  user_correction: "your correction",
  user_explicit: "your own notes",
  authoritative_issuer: "an official document",
  system_of_record: "a record or timetable",
  direct_participant: "notes by people involved",
  informal_third_party: "second-hand",
  derived_inference: "inferred",
  unknown: "a document",
};

/** "an official document": a source authority in words. */
export function authorityText(authority: string): string {
  return AUTHORITY[authority] ?? "a document";
}

/** How we know: always in words, never only a colour (wireframe §6). */
export function basis(version: Pick<FactVersion, "created_by" | "verification" | "source_authority">): string {
  if (version.created_by === "user") return "Your correction";
  const source = AUTHORITY[version.source_authority] ?? "a document";
  const confirmed = version.verification === "user_confirmed" ? " · confirmed by you" : "";
  return `Stated in ${source}${confirmed}`;
}

export type StatusTone = "good" | "warning" | "bad" | "neutral";

export function versionStatus(
  version: Pick<FactVersion, "claim_status" | "stale_after" | "valid_until">,
  now: Date = new Date(),
): { text: string; tone: StatusTone } {
  switch (version.claim_status) {
    case "superseded":
      return { text: "Replaced", tone: "neutral" };
    case "disputed":
      return { text: "Sources disagree", tone: "warning" };
    case "pending_verification":
      return { text: "Needs your decision", tone: "warning" };
    case "current":
      if (version.valid_until && new Date(version.valid_until) <= now) return { text: "Past", tone: "neutral" };
      if (version.stale_after && new Date(version.stale_after) <= now) return { text: "May be out of date", tone: "warning" };
      return { text: "Current", tone: "good" };
    default:
      return { text: version.claim_status, tone: "neutral" };
  }
}

const REASON: Record<string, string> = {
  FIRST_EVIDENCE: "first seen",
  REINFORCED: "seen again",
  SAME_SOURCE_NEWER_VERSION: "from a newer version of the document",
  OLDER_SOURCE_VERSION: "from an older version of the document",
  HIGHER_AUTHORITY: "from a more authoritative source",
  LOWER_AUTHORITY: "from a less authoritative source",
  NEWER_EQUAL_AUTHORITY: "newer information",
  OLDER_EQUAL_AUTHORITY: "older information",
  UNRESOLVED_CONFLICT: "sources disagree",
  USER_CORRECTION: "your correction",
  USER_CONFIRMED: "confirmed by you",
  BELOW_USER_CONFIRMED: "kept below your correction",
  CORRECTION_CHALLENGED_BY_AUTHORITY: "an official source disagrees with your correction",
  CONFIRMED_AS_NEW_VERSION: "you accepted the newer value",
  RESTATED_AS_CONFIRMED: "you confirmed this value",
  REJECTED_BY_USER: "you kept your correction",
  MISSING_FROM_NEW_VERSION: "no longer in the document",
  NO_CURRENT_EVIDENCE: "its source was removed",
  RESELECTED: "chosen again after a change",
  AUTHORITATIVE_TAG: "you marked its document authoritative",
  BELOW_AUTHORITATIVE_TAG: "below a document you marked authoritative",
  INDEPENDENT_CORROBORATION: "confirmed by independent sources",
  LESS_CORROBORATED: "fewer independent sources",
  CORRECTION_UNDONE: "your correction was undone",
};

export function reasonText(code: string): string {
  return REASON[code] ?? code.toLowerCase().replace(/_/g, " ");
}

/** The version that answers current questions, if any. */
export function currentVersion(fact: Fact): FactVersion | undefined {
  return fact.versions.find((v) => v.claim_status === "current");
}

export function needsAttention(fact: Fact): boolean {
  return fact.group_status === "disputed" || fact.versions.some((v) => v.claim_status === "pending_verification");
}

export function formatWhen(value: string | null | undefined): string | null {
  if (!value) return null;
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

/** The five kinds of information, in plain words (REQ-4.10-03). */
export const INFO_TYPE: Record<string, { label: string; hint: string }> = {
  observation: { label: "Observation", hint: "Recorded directly, for example in your calendar" },
  asserted_fact: { label: "Stated fact", hint: "Stated in a document or by you" },
  inference: { label: "Inference", hint: "Worked out from other information, not stated anywhere" },
  preference: { label: "Preference", hint: "Something you like or prefer" },
  prediction: { label: "Prediction", hint: "An expectation about the future, not a fact yet" },
};

export function infoTypeLabel(infoType: string | null | undefined): { label: string; hint: string } | null {
  if (!infoType) return null;
  return INFO_TYPE[infoType] ?? { label: infoType.replace(/_/g, " "), hint: "" };
}

/** Under this confidence an unconfirmed fact is shown as uncertain (as the API's labels). */
export const UNCERTAIN_BELOW = 0.7;

export function isUncertain(version: Pick<FactVersion, "confidence" | "verification">): boolean {
  return version.verification !== "user_confirmed" && version.confidence < UNCERTAIN_BELOW;
}

/** Words for the API's citation markers: uncertainty, conflict and stale evidence. */
export const MARKER: Record<string, { text: string; tone: StatusTone }> = {
  uncertain: { text: "Uncertain", tone: "warning" },
  conflict: { text: "Sources disagree", tone: "warning" },
  stale: { text: "May be out of date", tone: "warning" },
  superseded: { text: "Older value", tone: "neutral" },
  cancelled: { text: "Cancelled", tone: "neutral" },
};

export function markerView(marker: string): { text: string; tone: StatusTone } {
  return MARKER[marker] ?? { text: marker.replace(/_/g, " "), tone: "neutral" };
}
