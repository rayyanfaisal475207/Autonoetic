"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarClock, ChevronRight, NotebookText } from "lucide-react";
import Link from "next/link";

import { PanelError } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { fetchMe, queryKeys } from "@/lib/api";
import { briefKeys, fetchBriefs, STATUS_TEXT, whenText } from "@/lib/briefs";

const MODE_TEXT: Record<string, string> = {
  model: "Full brief",
  structured_only: "From your records",
  template: "From your records (written without AI)",
  minimal: "Not enough evidence",
};

/** Briefs (wireframes §14): the newest first; an outdated one says so. */
export function BriefsList() {
  const me = useQuery({ queryKey: queryKeys.me, queryFn: fetchMe });
  const briefs = useQuery({ queryKey: briefKeys.all, queryFn: fetchBriefs });
  const timeZone = me.data?.timezone ?? undefined;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Briefs"
        description={
          <>
            What changed, open commitments and questions to raise before a meeting, each with its sources. Use
            &ldquo;Prepare me&rdquo; on a{" "}
            <Link href="/calendar" className="font-medium text-primary underline-offset-4 hover:underline">
              calendar event
            </Link>{" "}
            or a project. Briefs for meetings with other people are also prepared ahead and offered two hours before.
          </>
        }
      />
      {briefs.isPending ? (
        <div className="grid gap-3 sm:grid-cols-2" aria-hidden>
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-28 w-full" />
          ))}
        </div>
      ) : null}
      {briefs.isError ? <PanelError error={briefs.error} onRetry={() => void briefs.refetch()} /> : null}
      {briefs.isSuccess && briefs.data.length === 0 ? (
        <EmptyState
          illustration="briefs"
          title="No briefs yet."
          description="Use Prepare me on a calendar event to get one."
          action={
            <Link href="/calendar" className="text-sm font-medium text-primary underline-offset-4 hover:underline">
              Open Calendar
            </Link>
          }
        />
      ) : null}
      {briefs.isSuccess && briefs.data.length > 0 ? (
        <ul className="grid gap-3 sm:grid-cols-2" aria-label="Briefs">
          {briefs.data.map((b) => (
            <li
              key={b.id}
              className="group relative flex flex-col gap-3 rounded-lg border bg-card p-4 shadow-xs transition-[box-shadow,transform,border-color] hover:-translate-y-px hover:border-primary/30 hover:shadow-md"
            >
              <div className="flex items-start gap-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary">
                  <NotebookText aria-hidden className="size-5" />
                </span>
                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <Link href={`/briefs/${b.id}`} className="font-medium text-foreground after:absolute after:inset-0 after:content-['']">
                    {b.title}
                  </Link>
                  {b.event_start_at ? (
                    <span className="flex items-center gap-1 text-small text-muted-foreground tabular">
                      <CalendarClock aria-hidden className="size-3.5" />
                      {whenText(b.event_start_at, timeZone)}
                    </span>
                  ) : null}
                </div>
                <ChevronRight aria-hidden className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={b.status === "outdated" ? "warning" : "neutral"}>{STATUS_TEXT[b.status] ?? b.status}</Badge>
                <span className="text-caption text-muted-foreground">
                  {MODE_TEXT[b.generation_mode] ?? b.generation_mode} · prepared {whenText(b.generated_at, timeZone)}
                </span>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
