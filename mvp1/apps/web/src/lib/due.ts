/**
 * Due dates in words and their urgency, shared by the goal, plan and commitment screens
 * (wireframe §18c due chip; plan §7.7).
 */

export type DueTone = "bad" | "warning" | "neutral";

/** When a date or date-time falls due: a date alone means the end of that local day. */
export function dueAt(value: string | null | undefined): number {
  if (!value) return Number.NaN;
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value);
  return (dateOnly ? new Date(`${value}T23:59:59`) : new Date(value)).getTime();
}

/** Whether the date has passed. */
export function isPast(value: string | null | undefined, now: number = Date.now()): boolean {
  const at = dueAt(value);
  return !Number.isNaN(at) && at < now;
}

/** "Due 15 Mar" from a date or date-time, in the browser's zone. Date-only values stay dates. */
export function formatDue(value: string | null | undefined): string | null {
  if (!value) return null;
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value);
  const d = dateOnly ? new Date(`${value}T00:00:00`) : new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
    ...(d.getFullYear() !== new Date().getFullYear() ? { year: "numeric" } : {}),
    ...(dateOnly ? {} : { hour: "2-digit", minute: "2-digit" }),
  }).format(d);
}

/** A due chip's tone: overdue is a conflict, within two days needs attention, otherwise neutral.
 * Nothing is urgent once the item is closed (`open` false). */
export function dueTone(
  value: string | null | undefined,
  overdue: boolean,
  now: number = Date.now(),
  open = true,
): DueTone {
  if (!open) return "neutral";
  if (overdue) return "bad";
  if (!value) return "neutral";
  const at = dueAt(value);
  if (Number.isNaN(at)) return "neutral";
  if (at - now <= 2 * 24 * 3600 * 1000) return "warning";
  return "neutral";
}
