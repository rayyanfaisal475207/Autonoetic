/** Words for the user's ratings (MVP2 10): every rating and undo is said, not only shown. */
export const RATING_TEXT: Record<string, string> = {
  relevant: "relevant",
  not_relevant: "not relevant",
  convincing: "convincing",
  partial: "partly convincing",
  not_convincing: "not convincing",
};

/** An answer's own relevance is asked as "Was this useful?". */
export const USEFUL_TEXT: Record<string, string> = { relevant: "useful", not_relevant: "not useful" };

/** What an undo left: the rating it restored, or none. */
export function undoneText(restored: string | null, what: string, words: Record<string, string> = RATING_TEXT): string {
  return restored
    ? `Undone. Your earlier rating of ${what} counts again: ${words[restored] ?? restored}.`
    : `Undone. You haven't rated ${what}.`;
}

/** Explanation trust (`GET /feedback/trust`, MVP2 10), in words. */
export interface TrustCounts {
  trust: number;
  ratings: number;
  convincing: number;
  partial: number;
  not_convincing: number;
}

export const EXPLANATION_TEXT: Record<string, string> = { answer: "Answers", suggestion: "Suggestions" };

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

/** "Trust 67% from 3 ratings: 2 convincing, 0 partly convincing, 1 not convincing." */
export function trustText(counts: TrustCounts): string {
  if (counts.ratings === 0) return "No ratings yet, so trust is at its starting point of 50%.";
  const n = counts.ratings === 1 ? "1 rating" : `${counts.ratings} ratings`;
  return (
    `Trust ${percent(counts.trust)} from ${n}: ${counts.convincing} convincing, ` +
    `${counts.partial} partly convincing, ${counts.not_convincing} not convincing.`
  );
}

/** The latest week against the one before it, in words; null with fewer than two weeks. */
export function trendText(weeks: readonly (TrustCounts & { week: string })[]): string | null {
  if (weeks.length < 2) return null;
  const last = weeks[weeks.length - 1]!;
  const before = weeks[weeks.length - 2]!;
  const now = Math.round(last.trust * 100);
  const then = Math.round(before.trust * 100);
  const when = `the week of ${weekLabel(before.week)}`;
  if (now === then) return `The week of ${weekLabel(last.week)}: unchanged at ${now}% from ${when}.`;
  return `The week of ${weekLabel(last.week)}: ${now > then ? "up" : "down"} to ${now}% from ${then}% in ${when}.`;
}

/** A week's Monday ("2026-12-07") as "7 Dec 2026", the same in every time zone. */
export function weekLabel(monday: string): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${monday}T00:00:00Z`),
  );
}
