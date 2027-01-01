import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { api, type InsightSnooze, type Insight, queryKeys, type Suggestion, unwrap } from "@/lib/api";
import { RULE_TEXT } from "@/lib/suggestions";

/** What kind of insight a feed item is, in words. Identity review items (MVP2 1), goal
 * check-ins (MVP3 M3-05) and connection expiry warnings (REQ-4.2-16) are feed items too. */
export const NEED_TEXT: Record<Insight["need_type"], string> = {
  ...RULE_TEXT,
  identity_review: "Identity review",
  goal_checkin: "Goal check-in",
  daily_briefing: "Daily briefing",
  connection_expiry: "Connection",
};

export const BADGE_EVENT = "notifications.badge";
/** A new feed item reached this client (MVP3 M3-13): IDs and flags only, never its text. */
export const CREATED_EVENT = "notification.created";
export const STREAM_PATH = "/api/v1/notifications/stream";

export const SNOOZE_DURATIONS = [
  { hours: 24, label: "1 day" },
  { hours: 72, label: "3 days" },
  { hours: 168, label: "1 week" },
] as const;

export function fetchFeed() {
  return unwrap(api().GET("/api/v1/notifications"));
}

/** The count in a ``notifications.badge`` event, or null if the data isn't one. */
export function parseBadge(data: string): number | null {
  try {
    const parsed = JSON.parse(data) as { event?: unknown; unread?: unknown };
    return typeof parsed.unread === "number" && parsed.unread >= 0 ? parsed.unread : null;
  } catch {
    return null;
  }
}

/** The ID and interrupt flag of a ``notification.created`` event, or null if the data isn't one. */
export function parseCreated(data: string): { id: string; interrupt: boolean } | null {
  try {
    const parsed = JSON.parse(data) as { notification_id?: unknown; interrupt?: unknown };
    if (typeof parsed.notification_id !== "string") return null;
    return { id: parsed.notification_id, interrupt: parsed.interrupt === true };
  } catch {
    return null;
  }
}

/** The newest item that arrived as an interruption while the app was open, to announce. */
export const ANNOUNCE_KEY = ["notifications", "announce"] as const;

/** The live unread count (REQ-4.16-01): the feed's count first, then each badge event from the
 * stream. A changed count refreshes the feed, and so does each new item (``notification.created``,
 * M3-13), so it shows at once. Without EventSource the feed's count stays. */
export function useUnreadCount(): number | undefined {
  const queryClient = useQueryClient();
  const unread = useQuery({ queryKey: queryKeys.unread, queryFn: async () => (await fetchFeed()).unread });
  useEffect(() => {
    if (typeof EventSource === "undefined") return;
    const source = new EventSource(STREAM_PATH);
    const onBadge = (event: MessageEvent<string>) => {
      const next = parseBadge(event.data);
      if (next === null) return;
      const before = queryClient.getQueryData<number>(queryKeys.unread);
      queryClient.setQueryData(queryKeys.unread, next);
      if (before !== next) void queryClient.invalidateQueries({ queryKey: queryKeys.notifications });
    };
    const onCreated = (event: MessageEvent<string>) => {
      const created = parseCreated(event.data);
      if (created === null) return;
      if (created.interrupt) queryClient.setQueryData(ANNOUNCE_KEY, created.id);
      void queryClient.invalidateQueries({ queryKey: queryKeys.notifications });
      void queryClient.invalidateQueries({ queryKey: queryKeys.unread });
      void queryClient.invalidateQueries({ queryKey: queryKeys.suggestions });
      void queryClient.invalidateQueries({ queryKey: SCHEDULED_KEY });
    };
    source.addEventListener(BADGE_EVENT, onBadge as EventListener);
    source.addEventListener(CREATED_EVENT, onCreated as EventListener);
    return () => {
      source.removeEventListener(BADGE_EVENT, onBadge as EventListener);
      source.removeEventListener(CREATED_EVENT, onCreated as EventListener);
      source.close();
    };
  }, [queryClient]);
  return unread.data;
}

export function badgeLabel(unread: number | undefined): string {
  if (!unread) return "Insights, none unread";
  return `Insights, ${unread} unread`;
}

export function insightStatus(n: Pick<Insight, "status">): { text: string; tone: "neutral" | "good" | "warning" } {
  switch (n.status) {
    case "unread":
      return { text: "New", tone: "good" };
    case "withdrawn":
      return { text: "Withdrawn", tone: "warning" };
    case "read":
    default:
      return { text: "Read", tone: "neutral" };
  }
}

/** What a snooze holds back, in words, using the feed to name items and topics. */
export function snoozeText(s: Pick<InsightSnooze, "scope" | "target">, feed: readonly Insight[] = []): string {
  if (s.scope === "need_type") {
    const label = NEED_TEXT[s.target as Insight["need_type"]];
    return label ? `All ${label.toLowerCase()} insights` : "A kind of insight";
  }
  if (s.scope === "topic") {
    const named = feed.find((n) => n.topic_key === s.target && n.status !== "withdrawn");
    return named ? `Insights about “${named.title}”` : "Insights about one topic";
  }
  for (const n of feed) {
    const item = n.items?.find((i) => i.id === s.target);
    if (item) return `Insights citing “${item.title}”`;
  }
  return "Insights citing one source item";
}

/** The durable schedule (`GET /notifications/scheduled`, M3-13; REQ-4.16-04, -06). */
export type ScheduledItem = Awaited<ReturnType<typeof fetchScheduled>>[number];
export const SCHEDULED_KEY = ["notifications", "scheduled"] as const;

export function fetchScheduled() {
  return unwrap(api().GET("/api/v1/notifications/scheduled"));
}

/** Why a scheduled item was not sent, in words (M3-13's reasons and gates). */
export function cancelText(item: Pick<ScheduledItem, "cancel_reason" | "failed_gate">): string {
  switch (item.cancel_reason) {
    case "STATE_CHANGED":
      return "What it was about changed, so it was not sent.";
    case "RESCHEDULED":
      return "Moved to a better time.";
    case "EXPIRED":
      return "Its time passed before it could be sent.";
    case "NEED_GONE":
      return "It was no longer needed.";
    case "EVIDENCE_DELETED":
      return "A source it cited was deleted.";
    case "DELIVERED_IN_APP":
      return "Shown in the app instead.";
    default:
      if (item.failed_gate || item.cancel_reason?.startsWith("GATE_")) return "It no longer passed every check when its time came.";
      return "Not sent.";
  }
}

/** The delivery band of a suggestion (REQ-4.15-08). The words are proposed (wireframe §23). */
export function bandBadge(band: Suggestion["delivery_band"] | undefined): { text: string; tone: "neutral" | "primary" | "warning" | "bad" } | null {
  switch (band) {
    case "insight":
      return { text: "Insight", tone: "neutral" };
    case "normal":
      return { text: "Notification", tone: "primary" };
    case "high":
      return { text: "High priority", tone: "warning" };
    case "critical":
      return { text: "Critical", tone: "bad" };
    default:
      return null;
  }
}

/** The goal a check-in is about: its topic is ``goal:<goal ID>`` (M3-05, M3-09). */
export function checkInGoal(n: Pick<Insight, "kind" | "topic_key">): string | null {
  if (n.kind !== "goal_checkin") return null;
  const match = /^goal:([0-9a-f-]{36})$/i.exec(n.topic_key);
  return match ? match[1]! : null;
}
