import type { components } from "@autonoetic/api-client";

import { api, unwrap } from "@/lib/api";
import { authorityText, reasonText } from "@/lib/memory";

export type Explanation = components["schemas"]["ExplanationOut"];
export type ExplainedEvidence = components["schemas"]["ExplainedEvidenceOut"];
export type GraphPath = components["schemas"]["GraphPathOut"];
export type WhyNot = components["schemas"]["WhyNotOut"];
export type WhyNotAlternative = components["schemas"]["WhyNotAlternativeOut"];

/** Why this answer (wireframe §15): read from what the answer recorded, never cached. */
export function fetchExplanation(messageId: string) {
  return unwrap(api().GET("/api/v1/answers/{message_id}/explanation", { params: { path: { message_id: messageId } } }));
}

/** The recorded alternatives to one cited item. Zero model calls. */
export function fetchWhyNot(kind: ExplainedEvidence["kind"], ref: string) {
  return unwrap(
    api().GET("/api/v1/why-not/{evidence_kind}/{evidence_ref}", {
      params: { path: { evidence_kind: kind, evidence_ref: ref } },
    }),
  );
}

const RELATION: Record<string, string> = {
  WORKS_ON: "works on",
  MEMBER_OF: "member of",
  SUPERVISES: "supervises",
  ATTENDS: "attends",
  ORGANIZES: "organizes",
  MENTIONS: "mentions",
  ABOUT_TOPIC: "about",
  OWES: "owes",
  EVIDENCED_BY: "stated in",
};

/** "works on": a graph edge in words. */
export function relationText(rel: string): string {
  return RELATION[rel] ?? rel.toLowerCase().replace(/_/g, " ");
}

const SOURCE_TYPE: Record<string, string> = {
  upload: "Upload",
  calendar: "Calendar",
  drive: "Drive",
  gmail: "Gmail",
  user: "You",
};

export function sourceTypeText(type: string | null | undefined): string | null {
  return type ? (SOURCE_TYPE[type] ?? type) : null;
}

/** "Project plan v2 (Drive) · current · an official document": one evidence line. */
export function evidenceLine(item: ExplainedEvidence): string {
  const parts: string[] = [];
  const kind = sourceTypeText(item.source_type);
  const version = item.kind === "chunk" && item.version_no ? ` v${item.version_no}` : "";
  parts.push(kind ? `${item.title}${version} (${kind})` : `${item.title}${version}`);
  if (item.freshness_state === "stale") parts.push("may be out of date");
  else if (item.is_current_version === false || item.reasons?.includes("earlier_value")) parts.push("earlier version");
  else parts.push("current");
  if (item.authority) parts.push(authorityText(item.authority));
  return parts.join(" · ");
}

const DISCLOSURE: Record<string, string> = {
  missing_access: "Some of your sources could not be used (disconnected, excluded or not permitted), so this answer may be incomplete.",
  stale: "Some of the evidence this answer cites may be out of date.",
  conflicting: "Your sources disagree about something this answer cites.",
  missing_time: "Nothing found states the date or time you asked about.",
  missing_place: "Nothing found states the place you asked about.",
  missing_person: "Nothing found states who it is.",
  missing_amount: "Nothing found states the amount you asked about.",
  missing_status: "Nothing found states its current status.",
  missing_contact: "Nothing found states the contact details you asked for.",
};

/** What an answer must say about its evidence (MVP2 6), in words. */
export function disclosureText(code: string): string {
  return DISCLOSURE[code] ?? code.replace(/_/g, " ");
}

const RETRIEVER: Record<string, string> = {
  structured: "structured",
  keyword: "keyword",
  semantic: "semantic",
  graph: "graph",
  recency: "recency",
};

export function retrieversText(retrievers: string[]): string {
  return retrievers.map((r) => RETRIEVER[r] ?? r).join(" · ");
}

const BLOCKED: Record<string, string> = {
  permission_lost: "permission lost",
  excluded: "excluded",
  deleting: "being deleted",
  consent_withdrawn: "consent withdrawn",
  sensitivity: "sensitive",
  removed: "removed",
  not_permitted: "not permitted for chat",
};

export function blockedText(blocked: Explanation["blocked"]): string {
  const sources = blocked.filter((b) => b.unit === "source");
  return sources
    .map((b) => `${b.count} ${b.count === 1 ? "source" : "sources"} ${BLOCKED[b.reason] ?? b.reason.replace(/_/g, " ")}`)
    .join(", ");
}

/** "Why not 12 December 2026?": the question an alternative answers. */
export function whyNotTitle(alternative: WhyNotAlternative): string {
  const what = alternative.value ?? (alternative.version_no ? `version ${alternative.version_no}` : "the other version");
  return `Why not ${what}?`;
}

/** The recorded reason, in words: never produced by a model (REQ-4.10-05). */
export function whyNotText(alternative: WhyNotAlternative): string {
  const what = alternative.value ? `“${alternative.value}”` : `Version ${alternative.version_no ?? ""}`.trim();
  const reason = alternative.reason_code
    ? alternative.reason_code === "NEWER_DOCUMENT_VERSION"
      ? "Recorded reason: a newer version of the same document."
      : `Recorded reason: ${reasonText(alternative.reason_code)}.`
    : "";
  if (alternative.relation === "replaced") return `${what} is the earlier version, replaced. ${reason}`.trim();
  if (alternative.relation === "runner_up") return `${what} was considered and not chosen. ${reason}`.trim();
  return `${what} is the current version; this answer cites an earlier one because the question asked about the past.`;
}
