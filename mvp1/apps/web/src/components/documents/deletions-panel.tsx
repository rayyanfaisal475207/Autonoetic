"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PipelineSteps } from "@/components/memory-ui/pipeline-steps";
import { SourceTile } from "@/components/memory-ui/source";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, type Deletion, describeError, queryKeys, unwrap } from "@/lib/api";

function when(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

function stateOf(d: Deletion): { text: string; tone: "good" | "warning" | "neutral" } {
  if (d.status === "completed") return { text: "Deleted and verified", tone: "good" };
  if (d.status === "partially_failed") return { text: "Not finished yet; retrying", tone: "warning" };
  return { text: "Deleting…", tone: "neutral" };
}

const STEPS = ["Deleted", "Removed from every store", "Verified"] as const;

/** Where a deletion is on its way to verified: never past "Removed" until the server says so. */
function stepOf(d: Deletion): number {
  if (d.status === "completed") return STEPS.length;
  if (d.tasks.length > 0 && d.tasks.every((t) => t.verified)) return 2;
  return 1;
}

function titleOf(d: Deletion, titles: Record<string, string>): string {
  if (d.scope === "source") {
    const count = d.items ?? 0;
    return `${titles[d.target] ?? "A source"}: all its data (${d.items_completed ?? 0} of ${count} item${count === 1 ? "" : "s"} deleted)`;
  }
  return titles[d.target] ?? "Document";
}

/**
 * Deletions with their verification (MVP1 5, E12). A deletion is only shown as done once the
 * server verified zero residue in every store; ``partially_failed`` is never shown as done.
 * A source's deletion (REQ-4.21-01) is one row for all its items; a failed deletion has a
 * Retry (the worker also retries by itself).
 */
export function DeletionsPanel({ titles }: { titles: Record<string, string> }) {
  const queryClient = useQueryClient();
  const deletions = useQuery({
    queryKey: queryKeys.deletions,
    queryFn: () => unwrap(api().GET("/api/v1/deletions")),
    refetchInterval: (query) =>
      query.state.data?.some((d) => d.status !== "completed") ? 1500 : false,
  });
  const retry = useMutation({
    mutationFn: (id: string) =>
      unwrap(api().POST("/api/v1/deletions/{request_id}/retry", { params: { path: { request_id: id } } })),
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.deletions }),
  });
  const all = deletions.data ?? [];
  const parents = new Set(all.filter((d) => d.scope === "source").map((d) => d.id));
  const recent = all
    .filter((d) => !d.parent_id || !parents.has(d.parent_id)) // an item of a source shows in its source's row
    .sort((a, b) => b.requested_at.localeCompare(a.requested_at))
    .slice(0, 5);
  if (recent.length === 0) return null;
  return (
    <section aria-labelledby="deletions-title" className="flex flex-col gap-3">
      <h2 id="deletions-title" className="text-h2">
        Recent deletions
      </h2>
      <Card className="overflow-hidden">
      <ul className="flex flex-col divide-y text-sm">
        {recent.map((d) => {
          const state = stateOf(d);
          const stores = d.tasks.map((t) => `${t.store} ${t.verified ? "✓" : "…"}`).join(" · ");
          return (
            <li key={d.id} className="flex flex-col gap-2.5 px-4 py-3">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <SourceTile type="document" className="opacity-70" />
                <div className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate font-medium">{titleOf(d, titles)}</span>
                  <span className="text-small text-muted-foreground">
                    requested {when(d.requested_at)}
                    {d.verified_at ? ` · verified ${when(d.verified_at)}` : ""}
                  </span>
                </div>
                <span role="status" aria-live="polite">
                  <Badge tone={state.tone}>{state.text}</Badge>
                </span>
                {d.status === "partially_failed" && d.retryable ? (
                  <Button size="sm" variant="outline" onClick={() => retry.mutate(d.id)} disabled={retry.isPending}>
                    Retry
                  </Button>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 sm:pl-12">
                <PipelineSteps
                  steps={STEPS}
                  current={stepOf(d)}
                  failed={d.status === "partially_failed"}
                  label={`Deletion of ${d.scope === "source" ? "a source's data" : (titles[d.target] ?? "the document")}`}
                />
                <span className="font-mono text-caption text-muted-foreground">{stores}</span>
              </div>
            </li>
          );
        })}
      </ul>
      </Card>
      {retry.error ? <p role="alert" className="text-sm text-destructive">{describeError(retry.error)}</p> : null}
    </section>
  );
}
