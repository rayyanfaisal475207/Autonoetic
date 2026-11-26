import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { EvalRun } from "@/lib/api";
import { formatMetric, latestRuns } from "@/lib/evaluation";
import { mockApi, renderWithQuery } from "@/test/render";

import { EvaluationView } from "./evaluation-view";


function run(id: string, condition: string, extra: Partial<EvalRun> = {}): EvalRun {
  return {
    id, world_id: "dev-01", condition, partition: "development", config_version: "unfrozen", git_sha: "abc1234def",
    model_keys: { answer: "stub/stub-v1" }, prompt_versions: {}, status: "succeeded", is_final: false,
    started_at: "2026-11-26T10:00:00Z", finished_at: "2026-11-26T10:03:00Z",
    metrics: { behaviour_accuracy: 0.69, citation_accuracy: 0.929, cases: 30 },
    checks: [
      { metric: "e06_recall_at_10", label: "Retrieval Recall@10 (E06)", value: 0.7917, comparator: ">=", target: 0.85, provisional: true, passed: false },
      { metric: "e12_residue", label: "Deletion residue (E12)", value: 0, comparator: "==", target: 0, provisional: false, passed: true },
    ],
    ...extra,
  };
}

const CASES = [
  { case_id: "Q-001", output: { status: "answered", answer: "14 March" }, scores: { behaviour: { behaviour_correct: true }, e06: { recall_at_10: 1 } }, latency_ms: 10, error: null },
  { case_id: "Q-017", output: { status: "answered", answer: "7 March" }, scores: { behaviour: { behaviour_correct: false }, e06: { recall_at_10: 0.5 } }, latency_ms: 10, error: null },
];

describe("EvaluationView", () => {
  it("shows the latest run's targets in words, other measures and cases with a failed-only filter", async () => {
    mockApi({
      "GET /api/v1/eval/runs": { status: 200, body: [run("r-c", "C"), run("r-b", "B"), run("old", "C", { started_at: "2026-11-20T10:00:00Z" })] },
      "GET /api/v1/eval/runs/r-c": { status: 200, body: { ...run("r-c", "C"), cases: CASES } },
      "GET /api/v1/eval/runs/r-b": { status: 200, body: { ...run("r-b", "B"), cases: [] } },
    });
    renderWithQuery(<EvaluationView />);
    const targets = await screen.findByRole("region", { name: "Targets" });
    const recall = within(targets).getByText("Retrieval Recall@10 (E06)").closest("li")!;
    expect(recall).toHaveTextContent("79.2 %");
    expect(recall).toHaveTextContent("target ≥ 85.0 %, provisional");
    expect(recall).toHaveTextContent("Below target");
    expect(within(targets).getByText("Deletion residue (E12)").closest("li")).toHaveTextContent("Meets target");
    expect(screen.getByText("Citation accuracy").nextSibling).toHaveTextContent("92.9 %");

    const cases = screen.getByRole("region", { name: "Cases" });
    expect(within(cases).getAllByRole("row")).toHaveLength(3);
    const user = userEvent.setup();
    await user.click(within(cases).getByLabelText("Failed only"));
    expect(within(cases).getAllByRole("row")).toHaveLength(2);
    expect(within(cases).getByRole("rowheader", { name: "Q-017" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "B · conventional RAG" }));
    expect(await screen.findByText(/B · conventional RAG ·/)).toBeInTheDocument();
  });

  it("tells a non-evaluator the view is internal", async () => {
    mockApi({ "GET /api/v1/eval/runs": { status: 404, body: { status: 404, code: "not_found" } } });
    renderWithQuery(<EvaluationView />);
    expect(await screen.findByText("The evaluation view is only for internal evaluators.")).toBeInTheDocument();
  });

  it("picks the newest run of each condition for the newest world", () => {
    const runs = [run("1", "B"), run("2", "C"), run("3", "C"), run("4", "A", { world_id: "dev-02" })];
    expect(latestRuns(runs).map((r) => r.id)).toEqual(["2", "1"]);
    expect(formatMetric("e12_residue", 0)).toBe("0");
    expect(formatMetric("e08_unsupported_rate", undefined)).toBe("–");
  });
});
