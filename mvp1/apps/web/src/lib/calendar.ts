import type { CalendarEvent, ConnectedCalendar } from "@/lib/api";

export type Tone = "good" | "warning" | "bad" | "neutral";

/** A calendar's sync state as the API reports it (MVP1 7 SyncStatusOut). */
export function syncView(calendar: ConnectedCalendar): { text: string; tone: Tone; busy: boolean } {
  const sync = calendar.sync;
  if (!calendar.selected || !sync) return { text: "Not collected", tone: "neutral", busy: false };
  switch (sync.state) {
    case "up_to_date":
      return { text: "Up to date", tone: "good", busy: false };
    case "connected":
      return { text: "First sync pending", tone: "neutral", busy: true };
    case "syncing":
      return { text: "Syncing", tone: "neutral", busy: true };
    case "delayed":
      return { text: "Delayed; retrying on the next sync", tone: "warning", busy: false };
    case "reauth_required":
      return { text: "Google access expired", tone: "warning", busy: false };
    case "error":
      return sync.error_code === "permission_lost"
        ? { text: "Can't read this calendar any more (removed or unshared)", tone: "bad", busy: false }
        : { text: "Sync failed; retrying on the next sync", tone: "bad", busy: false };
    case "disconnected":
      return { text: "Not collected", tone: "neutral", busy: false };
    default:
      return { text: "Status unknown", tone: "neutral", busy: false };
  }
}

export function relative(value: string | null | undefined, now: Date = new Date()): string | null {
  if (!value) return null;
  const minutes = Math.round((new Date(value).getTime() - now.getTime()) / 60000);
  const format = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  if (Math.abs(minutes) < 60) return format.format(minutes, "minute");
  const hours = Math.round(minutes / 60);
  if (Math.abs(hours) < 48) return format.format(hours, "hour");
  return format.format(Math.round(hours / 24), "day");
}

const DAYS: Record<string, string> = { MO: "Mon", TU: "Tue", WE: "Wed", TH: "Thu", FR: "Fri", SA: "Sat", SU: "Sun" };

/** A short reading of the RRULEs Google sends; anything unusual falls back to "Repeats". */
export function describeRecurrence(rules: string[]): string | null {
  const rule = rules.find((r) => r.startsWith("RRULE:"));
  if (!rule) return rules.length ? "Repeats" : null;
  const parts = Object.fromEntries(
    rule
      .slice("RRULE:".length)
      .split(";")
      .map((p) => p.split("=") as [string, string]),
  );
  const freq = { DAILY: "Daily", WEEKLY: "Weekly", MONTHLY: "Monthly", YEARLY: "Yearly" }[parts.FREQ ?? ""];
  if (!freq) return "Repeats";
  const days = parts.BYDAY ? ` on ${parts.BYDAY.split(",").map((d: string) => DAYS[d] ?? d).join(", ")}` : "";
  const count = parts.COUNT ? `, ${parts.COUNT} times` : "";
  return `${freq}${days}${count}`;
}

/** Day key and label for grouping, in the user's time zone. */
export function dayOf(event: CalendarEvent, timeZone: string): { key: string; label: string } {
  if (event.all_day && event.start_date) {
    const date = new Date(`${event.start_date}T00:00:00Z`);
    return {
      key: event.start_date,
      label: new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }).format(date),
    };
  }
  const instant = new Date(event.start_at ?? event.original_start_at ?? 0);
  const key = new Intl.DateTimeFormat("en-CA", { timeZone }).format(instant);
  const label = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long", timeZone }).format(instant);
  return { key, label };
}

export function timeRange(event: CalendarEvent, timeZone: string): string {
  if (event.all_day) return "All day";
  const format = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZone });
  const start = event.start_at ?? event.original_start_at;
  if (!start) return "";
  return event.end_at ? `${format.format(new Date(start))} – ${format.format(new Date(event.end_at))}` : format.format(new Date(start));
}
