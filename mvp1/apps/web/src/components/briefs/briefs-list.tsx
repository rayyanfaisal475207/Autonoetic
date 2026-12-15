"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { fetchMe, queryKeys } from "@/lib/api";
import { briefKeys, fetchBriefs, STATUS_TEXT, whenText } from "@/lib/briefs";

const MODE_TEXT: Record<string, string> = {
  model: "Full brief",
  structured_only: "From your records",
  template: "From your records (no model)",
  minimal: "Not enough evidence",
};

/** Briefs (wireframes §14): the newest first; an outdated one says so. */
export function BriefsList() {
  const me = useQuery({ queryKey: queryKeys.me, queryFn: fetchMe });
  const briefs = useQuery({ queryKey: briefKeys.all, queryFn: fetchBriefs });
  const timeZone = me.data?.timezone ?? undefined;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Briefs</h1>
        <p className="text-sm text-muted-foreground">
          What changed, open commitments and questions to raise before a meeting, each with its sources. Use
          &ldquo;Prepare me&rdquo; on a <Link href="/calendar" className="underline underline-offset-4">calendar event</Link>{" "}
          or a project. Briefs for meetings with other people are also prepared ahead and offered two hours before.
        </p>
      </div>
      {briefs.isPending ? <Pending label="Loading briefs" /> : null}
      {briefs.isError ? <PanelError error={briefs.error} onRetry={() => void briefs.refetch()} /> : null}
      {briefs.isSuccess && briefs.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">No briefs yet.</p>
      ) : null}
      {briefs.isSuccess && briefs.data.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-md border text-sm" aria-label="Briefs">
          {briefs.data.map((b) => (
            <li key={b.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2">
              <Link href={`/briefs/${b.id}`} className="font-medium underline-offset-4 hover:underline">
                {b.title}
              </Link>
              {b.event_start_at ? <span className="text-muted-foreground">{whenText(b.event_start_at, timeZone)}</span> : null}
              <Badge tone={b.status === "outdated" ? "warning" : "neutral"}>{STATUS_TEXT[b.status] ?? b.status}</Badge>
              <span className="ml-auto text-xs text-muted-foreground">
                {MODE_TEXT[b.generation_mode] ?? b.generation_mode} · prepared {whenText(b.generated_at, timeZone)}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
