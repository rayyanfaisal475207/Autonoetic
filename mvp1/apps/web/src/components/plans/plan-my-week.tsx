"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CalendarRange } from "lucide-react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { api, describeError, unwrap } from "@/lib/api";
import { goalKeys } from "@/lib/goals";
import { planKeys, type PlanRun } from "@/lib/plans";

/** Runs "Plan my week" (`POST /plans`, REQ-4.13-05) and hands the run to the caller. */
export function usePlanMyWeek(onDone?: (run: PlanRun) => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/plans")),
    onSuccess: (run) => {
      queryClient.setQueryData(planKeys.lastRun, run);
      void queryClient.invalidateQueries({ queryKey: planKeys.all });
      // The agent may propose milestones for confirmation (M3-08).
      if (run.milestone_ids.length > 0) void queryClient.invalidateQueries({ queryKey: goalKeys.all });
      onDone?.(run);
    },
  });
}

/** [Plan my week] outside the Plans screen: runs the planner, then opens the plan. */
export function PlanMyWeekButton({ variant = "primary" }: { variant?: "primary" | "outline" }) {
  const router = useRouter();
  const run = usePlanMyWeek(() => router.push("/plans"));
  return (
    <span className="inline-flex flex-col items-end gap-1">
      <Button variant={variant} loading={run.isPending} disabled={run.isPending} onClick={() => run.mutate()}>
        <CalendarRange aria-hidden />
        Plan my week
      </Button>
      {run.isError ? (
        <span role="alert" className="text-small text-destructive">
          {describeError(run.error)}
        </span>
      ) : null}
    </span>
  );
}
