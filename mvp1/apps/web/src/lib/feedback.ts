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
