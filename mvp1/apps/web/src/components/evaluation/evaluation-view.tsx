"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleCheck, CircleSlash, CircleX, Download, FlaskConical } from "lucide-react";
import { useState } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { cn } from "@/lib/utils";
import { api, ApiError, type EvalRun, type EvalRunDetail, queryKeys, unwrap } from "@/lib/api";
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

import { ProactiveTiles } from "./proactive-tiles";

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
  // A model-free MVP 3 run has no MVP 1 targets and no per-case answers: show only its tiles.
  const showTargets = !data.proactive || data.checks.some((c) => c.passed !== null);
  const showCases = !data.proactive || data.cases.length > 0;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3 rounded-lg bg-surface-sunken px-4 py-3 text-sm">
        <span className="font-medium">
          Run: {data.world_id.toUpperCase()} · {CONDITION_TEXT[data.condition] ?? data.condition} ·{" "}
          {formatWhen(data.started_at)} · {data.partition}
        </span>
        <span className="font-mono text-caption text-muted-foreground">
          models {Object.values(data.model_keys).join(", ")} · git {data.git_sha.slice(0, 7)}
        </span>
        <Button size="sm" variant="outline" className="ml-auto" onClick={() => download(data)}>
          <Download aria-hidden />
          Download report
        </Button>
      </div>

      {data.proactive ? <ProactiveTiles proactive={data.proactive} /> : null}

      {showTargets ? (
        <>
          <section aria-labelledby="targets-title" className="flex flex-col gap-3">
            <h2 id="targets-title" className="text-h2">
              Targets
            </h2>
            <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {data.checks.map((check) => {
                const status = checkStatus(check);
                const Icon = check.passed === true ? CircleCheck : check.passed === false ? CircleX : CircleSlash;
                return (
                  <li
                    key={check.metric}
                    className={cn(
                      "flex flex-col gap-1 rounded-lg border bg-card p-4 text-sm shadow-xs",
                      check.passed === false && "border-state-conflict/40",
                    )}
                  >
                    <span className="text-caption font-medium text-muted-foreground">{check.label}</span>
                    <span className="font-serif text-[1.75rem] leading-tight font-semibold tabular">{formatMetric(check.metric, check.value)}</span>
                    <span className="text-small text-muted-foreground">({targetText(check)})</span>
                    <Badge tone={status.tone} className="mt-1 w-fit">
                      <Icon aria-hidden />
                      <span aria-hidden>{status.symbol}</span> {status.text}
                    </Badge>
                  </li>
                );
              })}
            </ul>
          </section>

          <section aria-labelledby="metrics-title" className="flex flex-col gap-3">
            <h2 id="metrics-title" className="text-h2">
              Other measures
            </h2>
            <dl className="grid gap-2 text-sm sm:grid-cols-2 xl:grid-cols-4">
              {Object.entries(METRIC_LABELS).map(([metric, label]) => (
                <div key={metric} className="flex flex-col gap-0.5 rounded-lg bg-surface-sunken px-3 py-2.5">
                  <dt className="text-caption text-muted-foreground">{label}</dt>
                  <dd className="text-base font-semibold tabular-nums">{formatMetric(metric, data.metrics[metric])}</dd>
                </div>
              ))}
            </dl>
          </section>
        </>
      ) : null}

      {showCases ? (
        <section aria-labelledby="cases-title" className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-4">
            <h2 id="cases-title" className="text-h2">
              Cases
            </h2>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4" checked={failedOnly} onChange={(e) => setFailedOnly(e.target.checked)} />
              Failed only
            </label>
            <span className="text-sm text-muted-foreground" role="status">
              {cases.length} of {data.cases.length} shown
            </span>
          </div>
          <div className="overflow-x-auto rounded-lg border bg-card shadow-xs">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Case results</caption>
              <thead className="border-b bg-surface-sunken text-caption text-muted-foreground">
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
                    <tr key={c.case_id} className={cn("transition-colors hover:bg-muted/40", caseFailed(c) && "bg-state-conflict-soft/40")}>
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
      ) : null}
    </div>
  );
}

/**
 * One target across the latest run of each condition (plan §7.14): Autonoetic (C) in the
 * primary colour, the baselines in grey, the target as a dashed line. The bars are a picture
 * of the table below them, which is what assistive tech reads.
 */
function ConditionChart({ metric, label, runs }: { metric: string; label: string; runs: EvalRun[] }) {
  const rows = runs.map((run) => {
    const check = run.checks.find((c) => c.metric === metric);
    return { run, check, value: typeof check?.value === "number" ? check.value : null };
  });
  const target = rows.find((r) => r.check)?.check;
  const rate = formatMetric(metric, 0).endsWith("%");
  const top = rate ? 1 : Math.max(target?.target ?? 0, ...rows.map((r) => r.value ?? 0)) * 1.15 || 1;
  const at = (v: number) => `${Math.min(100, Math.max(0, (v / top) * 100))}%`;
  const id = `chart-${metric}`;
  return (
    <figure aria-labelledby={id} className="flex flex-col gap-3 rounded-lg border bg-card p-4 shadow-xs">
      <figcaption id={id} className="flex flex-col gap-0.5">
        <span className="text-sm font-medium text-foreground">{label}</span>
        {target ? <span className="text-caption text-muted-foreground">{targetText(target)}, dashed line</span> : null}
      </figcaption>
      <div aria-hidden className="flex flex-col gap-2">
        {rows.map(({ run, value }) => {
          const ours = run.condition === "C";
          return (
            <div
              key={run.id}
              title={`${CONDITION_TEXT[run.condition] ?? run.condition}: ${formatMetric(metric, value)}`}
              className="grid grid-cols-[8.5rem_minmax(0,1fr)_4.5rem] items-center gap-3 text-small"
            >
              <span className={cn("truncate", ours ? "font-semibold text-foreground" : "text-muted-foreground")}>
                {CONDITION_TEXT[run.condition] ?? run.condition}
              </span>
              <span className="relative h-3 rounded-r-[4px] bg-surface-sunken">
                {value !== null ? (
                  <span
                    className={cn("absolute inset-y-0 left-0 rounded-r-[4px]", ours ? "bg-primary" : "bg-muted-foreground")}
                    style={{ width: at(value) }}
                  />
                ) : null}
                {target && typeof target.target === "number" ? (
                  <span className="absolute -inset-y-1 border-l-2 border-dashed border-foreground/70" style={{ left: at(target.target) }} />
                ) : null}
              </span>
              <span className="text-right text-foreground tabular">{formatMetric(metric, value)}</span>
            </div>
          );
        })}
      </div>
      <details className="text-small">
        <summary className="w-fit cursor-pointer text-muted-foreground hover:text-foreground">Show as a table</summary>
        <table className="mt-2 w-full text-left">
          <caption className="sr-only">{label} by condition</caption>
          <thead className="text-caption text-muted-foreground">
            <tr>
              <th scope="col" className="py-1 pr-3 font-medium">Condition</th>
              <th scope="col" className="py-1 pr-3 font-medium">Value</th>
              <th scope="col" className="py-1 font-medium">Target</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map(({ run, check, value }) => (
              <tr key={run.id}>
                <th scope="row" className="py-1 pr-3 font-normal">{CONDITION_TEXT[run.condition] ?? run.condition}</th>
                <td className="py-1 pr-3 tabular">{formatMetric(metric, value)}</td>
                <td className="py-1">{check ? checkStatus(check).text : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

function Comparison({ runs }: { runs: EvalRun[] }) {
  const metrics = new Map<string, string>();
  for (const run of runs) for (const check of run.checks) if (!metrics.has(check.metric)) metrics.set(check.metric, check.label);
  if (runs.length < 2 || metrics.size === 0) return null;
  return (
    <section aria-labelledby="compare-title" className="flex flex-col gap-3">
      <h2 id="compare-title" className="text-h2">
        Conditions compared
      </h2>
      <p className="text-small text-muted-foreground">The latest run of each condition. Autonoetic is condition C.</p>
      <div className="grid gap-3 lg:grid-cols-2">
        {[...metrics.entries()].map(([metric, label]) => (
          <ConditionChart key={metric} metric={metric} label={label} runs={runs} />
        ))}
      </div>
    </section>
  );
}

/** The internal evaluation view (wireframe §9): evaluators only, synthetic results only. */
export function EvaluationView() {
  const runs = useQuery({ queryKey: queryKeys.evalRuns, queryFn: () => unwrap(api().GET("/api/v1/eval/runs")) });
  const [chosen, setChosen] = useState<string | null>(null);
  const header = (
    <PageHeader
      eyebrow={
        <span className="inline-flex items-center gap-1.5">
          <FlaskConical aria-hidden className="size-3.5" />
          Internal
        </span>
      }
      title="Evaluation"
      description={
        <>
          Internal: recorded harness runs on synthetic worlds. Runs are recorded by the harness (
          <code className="font-mono text-caption">python -m autonoetic_eval.harness</code>).
        </>
      }
    />
  );
  if (runs.isPending) return <div className="flex flex-col gap-6">{header}<Pending label="Loading runs" /></div>;
  if (runs.isError) {
    if (runs.error instanceof ApiError && runs.error.status === 404) {
      return (
        <div className="flex flex-col gap-6">
          {header}
          <p role="status" className="rounded-lg border border-dashed bg-surface-sunken/60 p-4 text-sm">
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
      <Comparison runs={latest} />
      <Card className="flex flex-col gap-4 p-4 sm:p-5">
        <div className="flex flex-wrap items-center gap-3">
          <div role="group" aria-label="Condition" className="flex flex-wrap gap-1.5">
            {latest.map((run) => (
              <Button key={run.id} size="sm" variant={run.id === current.id ? "default" : "outline"}
                aria-pressed={run.id === current.id} onClick={() => setChosen(run.id)}>
                {CONDITION_TEXT[run.condition] ?? run.condition}
              </Button>
            ))}
          </div>
          <p className="text-small text-muted-foreground sm:ml-auto">
            Config {current.config_version} {current.is_final ? "(frozen)" : "(not frozen)"}
          </p>
        </div>
        <RunDetail key={current.id} runId={current.id} />
      </Card>
    </div>
  );
}
