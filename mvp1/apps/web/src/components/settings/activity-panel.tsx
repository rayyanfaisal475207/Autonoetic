"use client";

import { useInfiniteQuery } from "@tanstack/react-query";

import { PanelError, Pending } from "@/components/panel-state";
import { Button } from "@/components/ui/button";
import { api, unwrap } from "@/lib/api";

const PAGE = 20;

function when(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

/**
 * SEC-11: what the user did, and what Autonoetic did for them, newest first. Sign-ins and
 * other security records are kept but not listed here.
 */
export function ActivityPanel() {
  const activity = useInfiniteQuery({
    queryKey: ["audit-events"],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(api().GET("/api/v1/audit-events", { params: { query: { limit: PAGE, cursor: pageParam } } })),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });

  if (activity.isPending) return <Pending label="Loading your activity" />;
  if (activity.isError) return <PanelError error={activity.error} onRetry={() => void activity.refetch()} />;
  const events = activity.data.pages.flatMap((p) => p.items);
  if (events.length === 0) return <p className="text-sm text-muted-foreground">Nothing yet.</p>;

  return (
    <div className="flex flex-col gap-3">
      <ol aria-label="Your activity" className="flex flex-col divide-y rounded-md border">
        {events.map((e) => (
          <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-4 py-2.5 text-sm">
            <span className="font-medium">{e.label}</span>
            <span className="text-muted-foreground">
              {e.actor === "you" ? "You" : "Autonoetic"} · <time dateTime={e.at}>{when(e.at)}</time>
            </span>
          </li>
        ))}
      </ol>
      {activity.hasNextPage ? (
        <Button
          variant="outline"
          size="sm"
          className="self-start"
          onClick={() => void activity.fetchNextPage()}
          disabled={activity.isFetchingNextPage}
        >
          {activity.isFetchingNextPage ? "Loading…" : "Show earlier activity"}
        </Button>
      ) : null}
    </div>
  );
}
