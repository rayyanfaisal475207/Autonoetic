"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, NotebookPen } from "lucide-react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { describeError } from "@/lib/api";
import { briefKeys, prepareBrief, prepareError } from "@/lib/briefs";

/** "Prepare me" (wireframes §14): makes a brief now for a calendar event or a project and
 * opens it. ``label`` names what it is for, for screen readers ("Prepare me for StudySync"). */
export function PrepareMe({
  eventId,
  projectId,
  label,
  text = "Prepare me",
  variant = "outline",
}: {
  eventId?: string;
  projectId?: string;
  label: string;
  text?: string;
  variant?: "outline" | "default";
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const prepare = useMutation({
    mutationFn: () => prepareBrief({ event_id: eventId ?? null, project_id: projectId ?? null }),
    onSuccess: (out) => {
      void queryClient.invalidateQueries({ queryKey: briefKeys.all });
      router.push(`/briefs/${out.brief.brief_id}`);
    },
  });
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button size="sm" variant={variant} aria-label={label} disabled={prepare.isPending} onClick={() => prepare.mutate()}>
        {prepare.isPending ? <Loader2 aria-hidden className="animate-spin" /> : <NotebookPen aria-hidden />}
        {prepare.isPending ? "Preparing…" : text}
      </Button>
      {prepare.isError ? (
        <span role="alert" className="text-xs text-destructive">
          {prepareError(prepare.error) ?? describeError(prepare.error)}
        </span>
      ) : null}
    </span>
  );
}
