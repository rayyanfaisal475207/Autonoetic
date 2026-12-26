import type { EvalCase, EvalCheck, EvalProactiveTile, EvalRun } from "@/lib/api";

const RATE = new Set([
  "e06_recall_at_10",
  "e06_mrr",
  "e06_ndcg_at_10",
  "e08_grounded_rate",
  "e08_unsupported_rate",
  "behaviour_accuracy",
  "answer_match_rate",
  "citation_accuracy",
]);

export const METRIC_LABELS: Record<string, string> = {
  behaviour_accuracy: "Behaviour accuracy (answer or abstain correctly)",
  answer_match_rate: "Answer match",
  citation_accuracy: "Citation accuracy",
  e06_mrr: "Retrieval MRR",
  e06_ndcg_at_10: "Retrieval nDCG@10",
  cases: "Cases",
  answered: "Answered",
  errors: "Errors",
};

export const CONDITION_TEXT: Record<string, string> = {
  A: "A · stateless",
  B: "B · conventional RAG",
  B_prime: "B′ · recency",
  C: "C · Autonoetic",
  D: "D · proactive",
};

/** Rates as percentages with one decimal; counts as they are; missing as a dash. */
export function formatMetric(metric: string, value: unknown): string {
  if (typeof value !== "number") return "–";
  if (RATE.has(metric)) return `${(value * 100).toFixed(1)} %`;
  return String(value);
}

export function targetText(check: EvalCheck): string {
  const op = check.comparator === ">=" ? "≥" : check.comparator === "<=" ? "≤" : "=";
  return `target ${op} ${formatMetric(check.metric, check.target)}${check.provisional ? ", provisional" : ""}`;
}

/** Said in words and with a symbol, never by colour alone. */
export function checkStatus(check: EvalCheck): { symbol: string; text: string; tone: "good" | "bad" | "neutral" } {
  if (check.passed === true) return { symbol: "✓", text: "Meets target", tone: "good" };
  if (check.passed === false) return { symbol: "✗", text: "Below target", tone: "bad" };
  return { symbol: "–", text: "Not measured", tone: "neutral" };
}

type Scores = {
  e06?: { recall_at_10?: number } | null;
  behaviour?: { behaviour_correct?: boolean | null; answer_match?: boolean | null };
};

export function caseFailed(c: EvalCase): boolean {
  const scores = c.scores as Scores;
  return Boolean(c.error) || scores.behaviour?.behaviour_correct === false;
}

export function caseSummary(c: EvalCase): { behaviour: string; recall: string; status: string; answer: string } {
  const scores = c.scores as Scores;
  const output = c.output as { status?: string; answer?: string };
  const correct = scores.behaviour?.behaviour_correct;
  return {
    behaviour: correct === true ? "✓ correct" : correct === false ? "✗ wrong" : "– not graded",
    recall: formatMetric("e06_recall_at_10", scores.e06?.recall_at_10),
    status: output.status ?? (c.error ? "error" : "–"),
    answer: (output.answer ?? "").slice(0, 160),
  };
}

/** The newest recorded run of each condition for the newest world. */
export function latestRuns(runs: EvalRun[]): EvalRun[] {
  if (runs.length === 0) return [];
  const world = runs[0]!.world_id;
  const seen = new Set<string>();
  const out: EvalRun[] = [];
  for (const run of runs) {
    if (run.world_id !== world || seen.has(run.condition)) continue;
    seen.add(run.condition);
    out.push(run);
  }
  const order = ["C", "B", "B_prime", "A", "D"];
  return out.sort((a, b) => order.indexOf(a.condition) - order.indexOf(b.condition));
}

/** MVP 3 measures are all shares in [0, 1]. */
export function formatShare(value: number | null | undefined): string {
  return typeof value === "number" ? `${(value * 100).toFixed(1)} %` : "–";
}

export function tileTarget(tile: EvalProactiveTile): string {
  if (tile.target === null) return `no target yet${tile.provisional ? ", provisional" : ""}`;
  const op = tile.comparator === ">=" ? "≥" : tile.comparator === "<=" ? "≤" : "=";
  return `target ${op} ${formatShare(tile.target)}${tile.provisional ? ", provisional" : ""}`;
}

/** A stage not built yet is said so, never shown as zero (M3-20). */
export function tileStatus(tile: EvalProactiveTile): { symbol: string; text: string; tone: "good" | "bad" | "neutral" | "warning" } {
  if (tile.status === "not_available") return { symbol: "–", text: "Not available: stage not built", tone: "neutral" };
  if (tile.passed === true) return { symbol: "✓", text: "Meets target", tone: "good" };
  if (tile.passed === false) return { symbol: "✗", text: "Below target", tone: "bad" };
  return { symbol: "–", text: tile.status === "partial" ? "Partly measured" : "Measured, no target", tone: tile.status === "partial" ? "warning" : "neutral" };
}

export const STAGE_TEXT: Record<string, string> = {
  measured: "measured",
  needs_database: "needs a database replay",
  unwired: "on main, not wired",
  not_available: "not built",
};
