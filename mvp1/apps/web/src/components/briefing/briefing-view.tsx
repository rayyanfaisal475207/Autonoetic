"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, FlaskConical, Info, RefreshCw, Sunrise } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";

import { PanelError } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { describeError } from "@/lib/api";
import {
  BRIEFING_SECTIONS,
  type Briefing,
  type BriefingItem,
  briefingKeys,
  briefMeNow,
  citationHref,
  citationText,
  dayText,
  fetchBriefing,
  fetchBriefingSettings,
  saveBriefingSettings,
} from "@/lib/briefing";

/** One item and its citations: every item in a briefing says what it was read from. */
function Item({ item }: { item: BriefingItem }) {
  return (
    <li className="flex flex-col gap-1">
      <span className="text-pretty">{item.text}</span>
      <span className="flex flex-wrap gap-1.5 text-caption text-muted-foreground">
        <span className="sr-only">Cited from:</span>
        {item.citations.map((c) => {
          const href = citationHref(c);
          const label = citationText(c);
          return href ? (
            <Link key={`${c.kind}:${c.id}`} href={href} className="rounded-sm underline-offset-2 hover:underline">
              {label}
            </Link>
          ) : (
            <span key={`${c.kind}:${c.id}`}>{label}</span>
          );
        })}
      </span>
    </li>
  );
}

function Sections({ briefing }: { briefing: Briefing }) {
  const shown = briefing.scope === "goals_only" ? BRIEFING_SECTIONS.filter((s) => s.key === "priorities") : BRIEFING_SECTIONS;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {shown.map((section) => {
        const items = briefing[section.key] as BriefingItem[];
        const headingId = `briefing-${section.key}`;
        return (
          <section key={section.key} aria-labelledby={headingId} className="flex flex-col gap-2 rounded-xl border bg-card p-4 shadow-xs">
            <h2 id={headingId} className="text-h3">
              {section.label}
            </h2>
            {items.length === 0 ? (
              <p className="text-sm text-muted-foreground">{section.empty}</p>
            ) : (
              <ul className="flex flex-col gap-3 text-sm">
                {items.map((item) => (
                  <Item key={item.id} item={item} />
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}

function TimeSetting() {
  const queryClient = useQueryClient();
  const id = useId();
  const settings = useQuery({ queryKey: briefingKeys.settings, queryFn: fetchBriefingSettings });
  const [time, setTime] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: saveBriefingSettings,
    onSuccess: (saved) => {
      queryClient.setQueryData(briefingKeys.settings, saved);
      setTime(null);
    },
  });
  if (!settings.isSuccess) return null;
  const value = time ?? settings.data.local_time;
  return (
    <form
      className="flex flex-wrap items-end gap-2 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate({ local_time: value });
      }}
    >
      <div className="flex flex-col gap-1">
        <Label htmlFor={id}>Daily briefing at</Label>
        <Input id={id} type="time" value={value} onChange={(e) => setTime(e.target.value)} className="h-9 w-32" />
      </div>
      <Button type="submit" size="sm" variant="outline" disabled={save.isPending || value === settings.data.local_time}>
        Save time
      </Button>
      <Button
        type="button"
        size="sm"
        variant="ghost"
        disabled={save.isPending}
        onClick={() => save.mutate({ enabled: !settings.data.enabled })}
      >
        {settings.data.enabled ? "Turn off the daily briefing" : "Turn on the daily briefing"}
      </Button>
      {save.isError ? <p role="alert" className="w-full text-destructive">{describeError(save.error)}</p> : null}
    </form>
  );
}

/** The daily briefing (REQ-4.19-01): today's schedule, at most three priorities, deadlines,
 * commitments, conflicts and a focus recommendation, every item cited. A demonstration
 * workflow (BR-11). */
export function BriefingView() {
  const queryClient = useQueryClient();
  const latest = useQuery({ queryKey: briefingKeys.latest, queryFn: fetchBriefing });
  const now = useMutation({
    mutationFn: briefMeNow,
    onSuccess: (made) => queryClient.setQueryData(briefingKeys.latest, made),
  });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Daily briefing"
        description="Your day from your own records: schedule, priorities, deadlines, commitments and conflicts, each with where it came from."
        actions={
          <Button onClick={() => now.mutate()} disabled={now.isPending}>
            <RefreshCw aria-hidden />
            Brief me now
          </Button>
        }
      />
      <p className="flex w-fit items-center gap-2 rounded-lg bg-surface-sunken px-3 py-2 text-small text-muted-foreground">
        <FlaskConical aria-hidden className="size-4 shrink-0" />
        Demonstration workflow. Nothing here is sent to anyone.
      </p>
      <TimeSetting />
      {now.isError ? <p role="alert" className="text-sm text-destructive">{describeError(now.error)}</p> : null}
      {latest.isPending ? <Skeleton className="h-48 w-full" aria-hidden /> : null}
      {latest.isError ? <PanelError error={latest.error} onRetry={() => void latest.refetch()} /> : null}
      {latest.isSuccess && latest.data === null ? (
        <EmptyState compact description="No briefing yet. It arrives at your briefing time, or ask for one now." />
      ) : null}
      {latest.isSuccess && latest.data ? (
        <article aria-label={`Briefing for ${dayText(latest.data.local_date)}`} className="flex flex-col gap-4">
          <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <Sunrise aria-hidden className="size-4" />
            {dayText(latest.data.local_date)}
            <Badge tone="neutral">{latest.data.trigger === "scheduled" ? "Scheduled" : "On demand"}</Badge>
            <span className="inline-flex items-center gap-1">
              <CalendarClock aria-hidden className="size-3.5" />
              {new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: latest.data.time_zone }).format(
                new Date(latest.data.generated_at),
              )}
            </span>
          </p>
          {latest.data.disclosure ? (
            <p role="note" className="flex items-start gap-2 rounded-lg border border-state-possible/30 bg-state-possible-soft/50 p-3 text-sm">
              <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-state-possible" />
              {latest.data.disclosure}
            </p>
          ) : null}
          <Sections briefing={latest.data} />
        </article>
      ) : null}
    </div>
  );
}
