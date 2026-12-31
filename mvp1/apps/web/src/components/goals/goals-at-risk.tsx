"use client";

import { useQueries, useQuery } from "@tanstack/react-query";
import { Target } from "lucide-react";

import { fetchGoal, fetchGoals, goalKeys, goalsRestingOn } from "@/lib/goals";

/**
 * Before a document is deleted: the goals that go with it (M3-05). A goal still in the
 * document's words with nothing else supporting it is deleted with the document, with its
 * milestones, checkpoints and history. Shown inside the delete confirmation, so the user is
 * warned first. Only goals found in sources can rest on one; the rest are the user's own.
 */
export function GoalsAtRisk({ documentId }: { documentId: string }) {
  const goals = useQuery({ queryKey: goalKeys.list, queryFn: fetchGoals });
  const found = (goals.data ?? []).filter((g) => g.goal.origin === "extraction_confirmed");
  const details = useQueries({
    queries: found.map((g) => ({ queryKey: goalKeys.detail(g.goal.goal_id), queryFn: () => fetchGoal(g.goal.goal_id) })),
  });
  const loaded = details.flatMap((d) => (d.data ? [d.data] : []));
  const atRisk = goalsRestingOn(documentId, loaded);
  const unsure = goals.isError || details.some((d) => d.isError);
  if (atRisk.length === 0 && !unsure) return null;
  return (
    <div role="alert" className="flex flex-col gap-1.5 rounded-lg border border-state-possible/30 bg-state-possible-soft px-3 py-2.5 text-sm">
      {atRisk.length > 0 ? (
        <>
          <p className="flex items-center gap-1.5 font-semibold text-state-possible">
            <Target aria-hidden className="size-4" />
            {atRisk.length === 1 ? "A goal is deleted with it" : `${atRisk.length} goals are deleted with it`}
          </p>
          <ul className="list-disc pl-5">
            {atRisk.map((g) => (
              <li key={g.goal.goal_id}>
                {g.goal.title}
                {g.milestones_total > 0 ? `, with its ${g.milestones_total} milestone${g.milestones_total === 1 ? "" : "s"}` : ""}
              </li>
            ))}
          </ul>
          <p>It rests only on this document. To keep it, first edit its title on the goal&apos;s page so it is in your own words.</p>
        </>
      ) : (
        <p>Couldn&apos;t check whether a goal rests on this document. A goal found only in it would be deleted with it.</p>
      )}
    </div>
  );
}
