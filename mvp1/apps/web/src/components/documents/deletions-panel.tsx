"use client";

import { useQuery } from "@tanstack/react-query";

import { Badge } from "@/components/ui/badge";
import { api, type Deletion, queryKeys, unwrap } from "@/lib/api";

function when(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

function stateOf(d: Deletion): { text: string; tone: "good" | "warning" | "neutral" } {
  if (d.status === "completed") return { text: "Deleted and verified", tone: "good" };
  if (d.status === "partially_failed") return { text: "Still removing from one store; retrying", tone: "warning" };
  return { text: "Deleting…", tone: "neutral" };
}

/**
 * Deletions with their verification (MVP1 5, E12). A deletion is only shown as done once the
 * server verified zero residue in every store; ``partially_failed`` is never shown as done.
 */
export function DeletionsPanel({ titles }: { titles: Record<string, string> }) {
  const deletions = useQuery({
    queryKey: queryKeys.deletions,
    queryFn: () => unwrap(api().GET("/api/v1/deletions")),
    refetchInterval: (query) =>
      query.state.data?.some((d) => d.status !== "completed") ? 1500 : false,
  });
  const recent = [...(deletions.data ?? [])].sort((a, b) => b.requested_at.localeCompare(a.requested_at)).slice(0, 5);
  if (recent.length === 0) return null;
  return (
    <section aria-labelledby="deletions-title" className="flex flex-col gap-2">
      <h2 id="deletions-title" className="text-base font-semibold">
        Recent deletions
      </h2>
      <ul className="flex flex-col divide-y rounded-md border text-sm">
        {recent.map((d) => {
          const state = stateOf(d);
          const stores = d.tasks.map((t) => `${t.store} ${t.verified ? "✓" : "…"}`).join(" · ");
          return (
            <li key={d.id} className="flex flex-wrap items-center gap-2 px-4 py-2">
              <span className="font-medium">{titles[d.target] ?? "Document"}</span>
              <span role="status" aria-live="polite">
                <Badge tone={state.tone}>{state.text}</Badge>
              </span>
              <span className="text-muted-foreground">
                requested {when(d.requested_at)}
                {d.verified_at ? ` · verified ${when(d.verified_at)}` : ""}
              </span>
              <span className="w-full text-xs text-muted-foreground sm:ml-auto sm:w-auto">{stores}</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
