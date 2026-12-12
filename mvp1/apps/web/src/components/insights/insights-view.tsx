"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useId, useState, type FormEvent } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, describeError, type Insight, type InsightFeed, queryKeys, type SnoozeScope, unwrap } from "@/lib/api";
import { formatWhen } from "@/lib/memory";
import { fetchFeed, insightStatus, NEED_TEXT, SNOOZE_DURATIONS, snoozeText } from "@/lib/notifications";

function useFeedUpdate() {
  const queryClient = useQueryClient();
  return (feed: (old: InsightFeed) => InsightFeed) => {
    const old = queryClient.getQueryData<InsightFeed>(queryKeys.notifications);
    if (old) {
      const next = feed(old);
      queryClient.setQueryData(queryKeys.notifications, next);
      queryClient.setQueryData(queryKeys.unread, next.unread);
    }
  };
}

/** Snooze menu: what to hold back (one cited item, the topic or the kind) and for how long. */
function SnoozeMenu({ insight, onDone }: { insight: Insight; onDone: (text: string) => void }) {
  const queryClient = useQueryClient();
  const id = useId();
  const options: { value: string; scope: SnoozeScope; target: string; label: string }[] = [
    ...(insight.items ?? []).map((item) => ({
      value: `item:${item.id}`,
      scope: "item" as const,
      target: item.id,
      label: `Only insights citing “${item.title}”`,
    })),
    { value: "topic", scope: "topic", target: insight.topic_key, label: "Insights about this" },
    // Snoozing a kind applies to suggestion rules; identity review items are snoozed one by one.
    ...(insight.kind === "suggestion"
      ? [
          {
            value: "need_type",
            scope: "need_type" as const,
            target: insight.need_type,
            label: `All ${NEED_TEXT[insight.need_type].toLowerCase()} insights`,
          },
        ]
      : []),
  ];
  const [choice, setChoice] = useState(options.find((o) => o.scope === "topic")!.value);
  const [hours, setHours] = useState<number>(SNOOZE_DURATIONS[0].hours);
  const snooze = useMutation({
    mutationFn: (o: { scope: SnoozeScope; target: string }) =>
      unwrap(api().POST("/api/v1/snoozes", { body: { scope: o.scope, target: o.target, hours } })),
    onSuccess: (row) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.snoozes });
      onDone(`Snoozed until ${formatWhen(row.until)}. When it ends, it is checked again before anything is shown.`);
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const o = options.find((x) => x.value === choice)!;
    snooze.mutate({ scope: o.scope, target: o.target });
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-3 rounded-md border p-3">
      <fieldset className="flex flex-col gap-1.5">
        <legend className="mb-1 text-sm font-medium">Snooze what?</legend>
        {options.map((o) => (
          <label key={o.value} className="flex items-center gap-2 text-sm">
            <input type="radio" name={`${id}-scope`} value={o.value} checked={choice === o.value}
              onChange={() => setChoice(o.value)} />
            {o.label}
          </label>
        ))}
      </fieldset>
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor={`${id}-hours`} className="text-sm font-medium">
          For
        </label>
        <select id={`${id}-hours`} value={hours} onChange={(e) => setHours(Number(e.target.value))}
          className="h-8 rounded-md border bg-background px-2 text-sm">
          {SNOOZE_DURATIONS.map((d) => (
            <option key={d.hours} value={d.hours}>
              {d.label}
            </option>
          ))}
        </select>
        <Button type="submit" size="sm" disabled={snooze.isPending}>
          Snooze
        </Button>
      </div>
      {snooze.isError ? <p role="alert" className="text-sm text-destructive">{describeError(snooze.error)}</p> : null}
    </form>
  );
}

function InsightItem({ insight }: { insight: Insight }) {
  const update = useFeedUpdate();
  const [menu, setMenu] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const status = insightStatus(insight);
  const read = useMutation({
    mutationFn: () =>
      unwrap(api().POST("/api/v1/notifications/{notification_id}/read", { params: { path: { notification_id: insight.id } } })),
    onSuccess: (row) =>
      update((old) => ({
        items: old.items.map((n) => (n.id === row.id ? row : n)),
        unread: old.unread - (insight.status === "unread" && row.status !== "unread" ? 1 : 0),
      })),
  });
  const titleId = `insight-${insight.id}`;
  return (
    <li>
      <article aria-labelledby={titleId} className="flex flex-col gap-2 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <h3 id={titleId} className={insight.status === "unread" ? "text-sm font-semibold" : "text-sm font-medium"}>
            {insight.title}
          </h3>
          <Badge tone={status.tone}>{status.text}</Badge>
        </div>
        <p className="text-sm">{insight.body}</p>
        {insight.kind === "identity_review" && insight.status !== "withdrawn" ? (
          <Link href="/people/review" className="w-fit text-sm underline underline-offset-4">
            Review possible duplicates
          </Link>
        ) : null}
        <p className="text-xs text-muted-foreground">
          {NEED_TEXT[insight.need_type]} · {formatWhen(insight.created_at)}
          {insight.read_at ? ` · read ${formatWhen(insight.read_at)}` : ""}
        </p>
        {insight.status !== "withdrawn" ? (
          <div className="flex flex-wrap gap-2">
            {insight.status === "unread" ? (
              <Button size="sm" variant="outline" disabled={read.isPending} onClick={() => read.mutate()}>
                Mark as read
              </Button>
            ) : null}
            <Button size="sm" variant="outline" aria-expanded={menu} aria-controls={`${titleId}-snooze`}
              onClick={() => setMenu((v) => !v)}>
              Snooze…
            </Button>
          </div>
        ) : null}
        {menu && insight.status !== "withdrawn" ? (
          <div id={`${titleId}-snooze`}>
            <SnoozeMenu insight={insight} onDone={(text) => {
              setDone(text);
              setMenu(false);
            }} />
          </div>
        ) : null}
        {done ? <p role="status" className="text-sm">{done}</p> : null}
        {read.isError ? <p role="alert" className="text-sm text-destructive">{describeError(read.error)}</p> : null}
      </article>
    </li>
  );
}

function Snoozes({ feed }: { feed: readonly Insight[] }) {
  const queryClient = useQueryClient();
  const snoozes = useQuery({ queryKey: queryKeys.snoozes, queryFn: () => unwrap(api().GET("/api/v1/snoozes")) });
  const end = useMutation({
    mutationFn: (id: string) => unwrap(api().DELETE("/api/v1/snoozes/{snooze_id}", { params: { path: { snooze_id: id } } })),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.snoozes }),
  });
  return (
    <section aria-labelledby="snoozes-title" className="flex flex-col gap-2">
      <h2 id="snoozes-title" className="text-base font-semibold">
        Snoozed
      </h2>
      {snoozes.isPending ? <Pending label="Loading snoozes" /> : null}
      {snoozes.isError ? <PanelError error={snoozes.error} onRetry={() => void snoozes.refetch()} /> : null}
      {snoozes.isSuccess && snoozes.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing is snoozed.</p>
      ) : null}
      {snoozes.isSuccess && snoozes.data.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-md border">
          {snoozes.data.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-2 px-4 py-2 text-sm">
              <span>{snoozeText(s, feed)}</span>
              <span className="text-muted-foreground">until {formatWhen(s.until)}</span>
              <Button size="sm" variant="ghost" className="ml-auto" disabled={end.isPending} onClick={() => end.mutate(s.id)}>
                End snooze
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {end.isError ? <p role="alert" className="text-sm text-destructive">{describeError(end.error)}</p> : null}
    </section>
  );
}

/** The insight feed (REQ-4.16-01, -05, -11): every delivered suggestion, its read state, and
 * snoozes by item, topic or kind. */
export function InsightsView() {
  const update = useFeedUpdate();
  const feed = useQuery({ queryKey: queryKeys.notifications, queryFn: fetchFeed });
  const readAll = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/notifications/read-all")),
    onSuccess: () =>
      update((old) => ({
        items: old.items.map((n) => (n.status === "unread" ? { ...n, status: "read", read_at: new Date().toISOString() } : n)),
        unread: 0,
      })),
  });
  const items = feed.data?.items ?? [];
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Insights</h1>
        <p className="text-sm text-muted-foreground">
          Every suggestion you were shown, newest first. A snoozed item, topic or kind stays quiet until the snooze ends,
          then is checked again. <Link href="/suggestions" className="underline underline-offset-2">This session&apos;s suggestion</Link>
        </p>
      </div>
      <section aria-labelledby="feed-title" className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="feed-title" className="text-base font-semibold">
            Feed
          </h2>
          {feed.isSuccess ? (
            <span className="text-sm text-muted-foreground" role="status">
              {feed.data.unread === 0 ? "All read" : `${feed.data.unread} unread`}
            </span>
          ) : null}
          <Button size="sm" variant="outline" className="ml-auto" disabled={readAll.isPending || !feed.data?.unread}
            onClick={() => readAll.mutate()}>
            Mark all as read
          </Button>
        </div>
        {feed.isPending ? <Pending label="Loading insights" /> : null}
        {feed.isError ? <PanelError error={feed.error} onRetry={() => void feed.refetch()} /> : null}
        {feed.isSuccess && items.length === 0 ? (
          <p className="text-sm text-muted-foreground">No insights yet. When a suggestion is shown, it is kept here.</p>
        ) : null}
        {items.length > 0 ? (
          <ul className="flex flex-col divide-y rounded-md border">
            {items.map((n) => (
              <InsightItem key={n.id} insight={n} />
            ))}
          </ul>
        ) : null}
        {readAll.isError ? <p role="alert" className="text-sm text-destructive">{describeError(readAll.error)}</p> : null}
      </section>
      <Snoozes feed={items} />
    </div>
  );
}
