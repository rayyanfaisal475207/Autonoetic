"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, ApiError, type EvalRunDetail, queryKeys, unwrap } from "@/lib/api";
import {
  CONDITION_TEXT,
  caseFailed,
  caseSummary,
  checkStatus,
  formatMetric,
  latestRuns,
  METRIC_LABELS,
  targetText,
} from "@/lib/evaluation";
import { formatWhen } from "@/lib/memory";

function download(run: EvalRunDetail) {
  const blob = new Blob([JSON.stringify(run, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `eval-${run.world_id}-${run.condition}-${run.started_at.slice(0, 10)}.json`;
  link.click();
  URL.revokeObjectURL(url);
}

function RunDetail({ runId }: { runId: string }) {
  const [failedOnly, setFailedOnly] = useState(false);
  const run = useQuery({
    queryKey: queryKeys.evalRun(runId),
    queryFn: () => unwrap(api().GET("/api/v1/eval/runs/{run_id}", { params: { path: { run_id: runId } } })),
  });
  if (run.isPending) return <Pending label="Loading the run" />;
  if (run.isError) return <PanelError error={run.error} onRetry={() => void run.refetch()} />;
  const data = run.data;
  const cases = failedOnly ? data.cases.filter(caseFailed) : data.cases;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span>
          Run: {data.world_id.toUpperCase()} · {CONDITION_TEXT[data.condition] ?? data.condition} ·{" "}
          {formatWhen(data.started_at)} · {data.partition}
        </span>
        <span className="text-muted-foreground">
          models {Object.values(data.model_keys).join(", ")} · git {data.git_sha.slice(0, 7)}
        </span>
        <Button size="sm" variant="outline" className="ml-auto" onClick={() => download(data)}>
          Download report
        </Button>
      </div>

      <section aria-labelledby="targets-title" className="flex flex-col gap-2">
        <h2 id="targets-title" className="text-base font-semibold">
          Targets
        </h2>
        <ul className="flex flex-col divide-y rounded-md border">
          {data.checks.map((check) => {
            const status = checkStatus(check);
            return (
              <li key={check.metric} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2 text-sm">
                <span className="min-w-56 font-medium">{check.label}</span>
                <span className="tabular-nums">{formatMetric(check.metric, check.value)}</span>
                <span className="text-muted-foreground">({targetText(check)})</span>
                <Badge tone={status.tone} className="ml-auto">
                  <span aria-hidden>{status.symbol}</span> {status.text}
                </Badge>
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby="metrics-title" className="flex flex-col gap-2">
        <h2 id="metrics-title" className="text-base font-semibold">
          Other measures
        </h2>
        <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1 text-sm">
          {Object.entries(METRIC_LABELS).map(([metric, label]) => (
            <div key={metric} className="contents">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="tabular-nums">{formatMetric(metric, data.metrics[metric])}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="cases-title" className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-4">
          <h2 id="cases-title" className="text-base font-semibold">
            Cases
          </h2>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={failedOnly} onChange={(e) => setFailedOnly(e.target.checked)} />
            Failed only
          </label>
          <span className="text-sm text-muted-foreground" role="status">
            {cases.length} of {data.cases.length} shown
          </span>
        </div>
        <div className="overflow-x-auto rounded-md border">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Case results</caption>
            <thead className="border-b bg-muted/40">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">Case</th>
                <th scope="col" className="px-3 py-2 font-medium">Behaviour</th>
                <th scope="col" className="px-3 py-2 font-medium">Status</th>
                <th scope="col" className="px-3 py-2 font-medium">Recall@10</th>
                <th scope="col" className="px-3 py-2 font-medium">Answer or error</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {cases.map((c) => {
                const s = caseSummary(c);
                return (
                  <tr key={c.case_id}>
                    <th scope="row" className="px-3 py-2 font-mono text-xs font-normal">{c.case_id}</th>
                    <td className="px-3 py-2">{s.behaviour}</td>
                    <td className="px-3 py-2">{s.status}</td>
                    <td className="px-3 py-2 tabular-nums">{s.recall}</td>
                    <td className="px-3 py-2">{c.error ?? s.answer}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

/** The internal evaluation view (wireframe §9): evaluators only, synthetic results only. */
export function EvaluationView() {
  const runs = useQuery({ queryKey: queryKeys.evalRuns, queryFn: () => unwrap(api().GET("/api/v1/eval/runs")) });
  const [chosen, setChosen] = useState<string | null>(null);
  const header = (
    <div className="flex flex-col gap-1">
      <h1 className="text-2xl font-semibold tracking-tight">Evaluation</h1>
      <p className="text-sm text-muted-foreground">
        Internal: recorded harness runs on synthetic worlds. Runs are recorded by the harness
        (<code>python -m autonoetic_eval.harness</code>).
      </p>
    </div>
  );
  if (runs.isPending) return <div className="flex flex-col gap-6">{header}<Pending label="Loading runs" /></div>;
  if (runs.isError) {
    if (runs.error instanceof ApiError && runs.error.status === 404) {
      return (
        <div className="flex flex-col gap-6">
          {header}
          <p role="status" className="rounded-md border p-4 text-sm">
            The evaluation view is only for internal evaluators.
          </p>
        </div>
      );
    }
    return <div className="flex flex-col gap-6">{header}<PanelError error={runs.error} onRetry={() => void runs.refetch()} /></div>;
  }
  const latest = latestRuns(runs.data);
  if (latest.length === 0) {
    return (
      <div className="flex flex-col gap-6">
        {header}
        <p className="text-sm text-muted-foreground">No runs recorded yet.</p>
      </div>
    );
  }
  const current = latest.find((r) => r.id === chosen) ?? latest[0]!;
  return (
    <div className="flex flex-col gap-6">
      {header}
      <p className="text-sm">
        Config {current.config_version} {current.is_final ? "(frozen)" : "(not frozen)"}
      </p>
      <div role="group" aria-label="Condition" className="flex flex-wrap gap-2">
        {latest.map((run) => (
          <Button key={run.id} size="sm" variant={run.id === current.id ? "default" : "outline"}
            aria-pressed={run.id === current.id} onClick={() => setChosen(run.id)}>
            {CONDITION_TEXT[run.condition] ?? run.condition}
          </Button>
        ))}
      </div>
      <RunDetail key={current.id} runId={current.id} />
    </div>
  );
}
