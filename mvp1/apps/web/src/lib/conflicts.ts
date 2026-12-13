import { api, type ConflictCard, type ConflictVersion, unwrap } from "@/lib/api";
import { authorityText, factTitle, reasonText } from "@/lib/memory";

/** "CS-401 midterm · time": what the card is about, worded as on the Memory screen. */
export function cardTitle(card: Pick<ConflictCard, "subject" | "qualifier" | "predicate">): string {
  return factTitle({
    subject: { name: card.subject?.name ?? "Something" } as Parameters<typeof factTitle>[0]["subject"],
    qualifier: card.qualifier,
    predicate: card.predicate,
  });
}

/** The card's state as a badge: a dispute waits for the user. */
export function cardBadge(card: ConflictCard): { text: string; tone: "warning" | "neutral" } {
  if (card.status === "open") {
    return { text: card.current_version_id ? "Open" : "Disputed", tone: "warning" };
  }
  return { text: "Resolved", tone: "neutral" };
}

/** Why the current value is current, or why there is none, in words (REQ-4.7-09). */
export function whyText(card: ConflictCard): string {
  const current = card.versions.find((v) => v.is_current);
  if (card.current_reason_code) {
    const detail = current?.selection_reason_detail ? `: ${current.selection_reason_detail}` : "";
    return `Why this one is current: ${reasonText(card.current_reason_code)} (${card.current_reason_code}${detail})`;
  }
  return `Why there is no current value: ${reasonText(card.opened_reason)} (${card.opened_reason})`;
}

/** "Signed SOW v2.txt", "notice.eml (2 copies of one source)" for each source of a version. */
export function sourceText(version: ConflictVersion): string {
  if (version.sources.length === 0) return version.created_by === "user" ? "You" : "No source left";
  return version.sources
    .map((s) => (s.copies > 1 ? `${s.document_title} (${s.copies} copies of one source)` : s.document_title))
    .join(", ");
}

export function versionAuthority(version: ConflictVersion): string {
  return version.created_by === "user" ? "your correction" : authorityText(version.source_authority);
}

export function choiceText(choice: string): string {
  return choice === "keep" ? "You kept the current value" : choice === "choose" ? "You chose another value" : "You said both were wrong";
}

export async function fetchConflicts() {
  return unwrap(api().GET("/api/v1/conflicts"));
}

export type Answer =
  | { choice: "keep" }
  | { choice: "choose"; version_id: string }
  | { choice: "both_wrong"; value: string; note?: string | null };

export async function resolveCard(card: ConflictCard, answer: Answer) {
  return unwrap(
    api().POST("/api/v1/conflicts/{conflict_id}/resolve", {
      params: { path: { conflict_id: card.id }, header: { "if-match": `"${card.row_version}"` } },
      body: answer,
    }),
  );
}

export async function undoCorrection(correctionId: string) {
  return unwrap(
    api().POST("/api/v1/memory/corrections/{correction_id}/undo", {
      params: { path: { correction_id: correctionId } },
    }),
  );
}

/** The undo stays offered for ten minutes (REQ-4.7-17). */
export function canUndo(card: ConflictCard, now: Date = new Date()): boolean {
  return Boolean(card.undo_correction_id && card.undo_until && new Date(card.undo_until) > now);
}
