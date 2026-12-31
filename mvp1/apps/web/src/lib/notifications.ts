import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { api, type InsightSnooze, type Insight, queryKeys, unwrap } from "@/lib/api";
import { RULE_TEXT } from "@/lib/suggestions";

/** What kind of insight a feed item is, in words. Identity review items (MVP2 1) and goal
 * check-ins (MVP3 M3-05) are feed items too. */
export const NEED_TEXT: Record<Insight["need_type"], string> = {
  ...RULE_TEXT,
  identity_review: "Identity review",
  goal_checkin: "Goal check-in",
  daily_briefing: "Daily briefing",
};

export const BADGE_EVENT = "notifications.badge";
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

/** The live unread count (REQ-4.16-01): the feed's count first, then each badge event from the
 * stream. A changed count refreshes the feed. Without EventSource the feed's count stays. */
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
    source.addEventListener(BADGE_EVENT, onBadge as EventListener);
    return () => {
      source.removeEventListener(BADGE_EVENT, onBadge as EventListener);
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
