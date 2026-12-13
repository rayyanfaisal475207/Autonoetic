"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { PrepareMe } from "@/components/briefs/prepare-me";
import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { api, type CalendarEvent, queryKeys, unwrap } from "@/lib/api";
import { dayOf, describeRecurrence, timeRange } from "@/lib/calendar";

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

  if (events.isPending) return <Pending label="Loading events" />;
  if (events.isError) return <PanelError error={events.error} onRetry={() => void events.refetch()} title="Events couldn't load" />;
  if (events.data.length === 0) {
    return <p className="text-sm text-muted-foreground">Nothing in the next 7 days from your selected calendars.</p>;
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
          <h3 id="repeating-title" className="mb-1 text-sm font-semibold">
            Repeating
          </h3>
          <ul className="flex flex-col divide-y rounded-md border text-sm">
            {series.map((event) => (
              <li key={event.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2">
                <span className="font-medium">{event.title ?? "(no title)"}</span>
                <span className="text-muted-foreground">
                  {describeRecurrence(event.recurrence)} · {timeRange(event, timeZone)}
                </span>
                {event.location ? <span className="text-muted-foreground">· {event.location}</span> : null}
                <span className="ml-auto text-xs text-muted-foreground">{event.calendar}</span>
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs text-muted-foreground">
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
          <section key={key} aria-labelledby={`day-${key}`}>
            <h3 id={`day-${key}`} className="mb-1 text-sm font-semibold">
              {group.label}
            </h3>
            <ul className="flex flex-col divide-y rounded-md border text-sm">
              {group.items.map((event) => {
                const cancelled = event.status === "cancelled";
                return (
                  <li key={event.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2">
                    <span className="w-32 shrink-0 text-muted-foreground">{timeRange(event, timeZone)}</span>
                    <span className={cancelled ? "line-through" : "font-medium"}>
                      {event.title ?? (cancelled ? "Cancelled occurrence" : "(no title)")}
                    </span>
                    {cancelled ? <Badge tone="warning">Cancelled</Badge> : null}
                    {event.recurring_event_id && !cancelled ? <Badge>Moved occurrence</Badge> : null}
                    {event.location ? <span className="text-muted-foreground">· {event.location}</span> : null}
                    <span className="ml-auto text-xs text-muted-foreground">{event.calendar}</span>
                    {cancelled ? null : (
                      <PrepareMe eventId={event.id} label={`Prepare me for ${event.title ?? "this event"}`} />
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
    </div>
  );
}
