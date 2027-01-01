/** The kinds and periods of the "Everything remembered" list (REQ-4.11-01). */

export type ItemKind = "fact" | "preference" | "interest" | "observation" | "document_summary";

export const ITEM_KINDS: { value: ItemKind; label: string }[] = [
  { value: "fact", label: "Facts" },
  { value: "preference", label: "Preferences" },
  { value: "interest", label: "Interests" },
  { value: "observation", label: "Observations" },
  { value: "document_summary", label: "Document summaries" },
];

export type Period = "all" | "week" | "month" | "quarter" | "year";

export const PERIODS: { value: Period; label: string }[] = [
  { value: "all", label: "Any time" },
  { value: "week", label: "Past 7 days" },
  { value: "month", label: "Past 30 days" },
  { value: "quarter", label: "Past 90 days" },
  { value: "year", label: "Past year" },
];

const DAYS: Record<Exclude<Period, "all">, number> = { week: 7, month: 30, quarter: 90, year: 365 };

/** The period as the API's ``since`` (inclusive) and ``until`` (exclusive), ISO 8601 with Z. */
export function periodRange(period: Period, now: Date): { since?: string; until?: string } {
  if (period === "all") return {};
  const day = 24 * 60 * 60 * 1000;
  // Whole days, so the query key stays the same for the day and the list is not refetched.
  const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  return { since: new Date(today - DAYS[period] * day).toISOString() };
}
