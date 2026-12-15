"use client";

import { useQuery } from "@tanstack/react-query";
import { MapPin, Repeat } from "lucide-react";
import { useMemo } from "react";

import { PrepareMe } from "@/components/briefs/prepare-me";
import { PanelError } from "@/components/panel-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { api, type CalendarEvent, queryKeys, unwrap } from "@/lib/api";
import { dayOf, describeRecurrence, timeRange } from "@/lib/calendar";

/** The day as a calendar leaf: month and day number, read from the day's key (YYYY-MM-DD). */
function DayLeaf({ day }: { day: string }) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!match) return null;
  const month = new Intl.DateTimeFormat(undefined, { month: "short", timeZone: "UTC" }).format(new Date(`${day}T00:00:00Z`));
  return (
    <span aria-hidden className="flex w-14 shrink-0 flex-col items-center overflow-hidden rounded-lg border bg-card shadow-xs">
      <span className="w-full bg-primary py-0.5 text-center text-[0.625rem] font-semibold tracking-wide text-primary-foreground uppercase">
        {month}
      </span>
      <span className="py-1 font-serif text-xl leading-none font-semibold tabular">{Number(match[3])}</span>
    </span>
  );
}

function startOfToday(): Date {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

/**
 * The next 7 days from eligible calendars (`GET /calendar/events`), in the user's time zone.
 * ``syncedAt`` (the newest successful sync) is part of the query key, so the list reloads when
 * a sync brings new data rather than showing what was there when the page opened.
 */
export function UpcomingEvents({ timeZone, syncedAt }: { timeZone: string; syncedAt: string }) {
  const range = useMemo(() => {
    const start = startOfToday();
    const end = new Date(start.getTime() + 7 * 24 * 3600 * 1000);
    return { start: start.toISOString(), end: end.toISOString() };
  }, []);
  const events = useQuery({
    queryKey: [...queryKeys.events(range.start, range.end), syncedAt],
    queryFn: () => unwrap(api().GET("/api/v1/calendar/events", { params: { query: range } })),
  });

  if (events.isPending) {
    return (
      <div className="flex flex-col gap-2" aria-hidden>
        <Skeleton className="h-14 w-full" />
        <Skeleton className="h-14 w-full" />
      </div>
    );
  }
  if (events.isError) return <PanelError error={events.error} onRetry={() => void events.refetch()} title="Events couldn't load" />;
  if (events.data.length === 0) {
    return (
      <p className="rounded-lg border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
        Nothing in the next 7 days from your selected calendars.
      </p>
    );
  }

  // Recurring series are stored as one master (occurrences aren't expanded until MVP1 6), so
  // they are listed by their rule, not under the date their series started.
  const series = events.data.filter((e) => e.recurrence.length > 0);
  const dated = events.data.filter((e) => e.recurrence.length === 0);
  const groups = new Map<string, { label: string; items: CalendarEvent[] }>();
  for (const event of dated) {
    const { key, label } = dayOf(event, timeZone);
    const group = groups.get(key) ?? { label, items: [] };
    group.items.push(event);
    groups.set(key, group);
  }

  return (
    <div className="flex flex-col gap-4">
      {series.length > 0 ? (
        <section aria-labelledby="repeating-title">
          <h3 id="repeating-title" className="mb-2 flex items-center gap-1.5 text-sm font-semibold">
            <Repeat aria-hidden className="size-4 text-muted-foreground" />
            Repeating
          </h3>
          <ul className="flex flex-col divide-y rounded-lg border bg-card text-sm shadow-xs">
            {series.map((event) => (
              <li key={event.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
                <span className="font-medium">{event.title ?? "(no title)"}</span>
                <span className="text-muted-foreground">
                  {describeRecurrence(event.recurrence)} · {timeRange(event, timeZone)}
                </span>
                {event.location ? <span className="text-muted-foreground">· {event.location}</span> : null}
                <span className="ml-auto rounded-sm bg-surface-sunken px-1.5 py-0.5 text-caption text-muted-foreground">{event.calendar}</span>
              </li>
            ))}
          </ul>
          <p className="mt-1.5 text-caption text-muted-foreground">
            Moved or cancelled occurrences of a series are listed on their day.
          </p>
        </section>
      ) : null}
      {dated.length === 0 && series.length > 0 ? (
        <p className="text-sm text-muted-foreground">No one-off events in the next 7 days.</p>
      ) : null}
      {[...groups.entries()]
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([key, group]) => (
          <section key={key} aria-labelledby={`day-${key}`} className="flex gap-4">
            <DayLeaf day={key} />
            <div className="flex min-w-0 flex-1 flex-col gap-2">
            <h3 id={`day-${key}`} className="text-sm font-semibold">
              {group.label}
            </h3>
            <ul className="flex flex-col divide-y rounded-lg border bg-card text-sm shadow-xs">
              {group.items.map((event) => {
                const cancelled = event.status === "cancelled";
                return (
                  <li
                    key={event.id}
                    className="relative flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 pr-3 pl-5 before:absolute before:top-2.5 before:bottom-2.5 before:left-2 before:w-0.5 before:rounded-full before:bg-source-calendar"
                  >
                    <span className="w-36 shrink-0 text-small text-muted-foreground tabular">{timeRange(event, timeZone)}</span>
                    <span className={cancelled ? "text-muted-foreground line-through" : "font-medium"}>
                      {event.title ?? (cancelled ? "Cancelled occurrence" : "(no title)")}
                    </span>
                    {cancelled ? <Badge tone="warning">Cancelled</Badge> : null}
                    {event.recurring_event_id && !cancelled ? <Badge>Moved occurrence</Badge> : null}
                    {event.location ? (
                      <span className="flex items-center gap-1 text-small text-muted-foreground">
                        <MapPin aria-hidden className="size-3.5" />
                        {event.location}
                      </span>
                    ) : null}
                    <span className="ml-auto rounded-sm bg-surface-sunken px-1.5 py-0.5 text-caption text-muted-foreground">{event.calendar}</span>
                    {cancelled ? null : (
                      <PrepareMe eventId={event.id} label={`Prepare me for ${event.title ?? "this event"}`} />
                    )}
                  </li>
                );
              })}
            </ul>
            </div>
          </section>
        ))}
    </div>
  );
}
