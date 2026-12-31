"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellOff, CalendarClock, CheckCheck, Clock, ListTodo, Target, Users } from "lucide-react";
import Link from "next/link";
import { useId, useState, type FormEvent } from "react";

import { EvidenceDrawer, type EvidenceTarget } from "@/components/chat/evidence-drawer";
import { CheckpointCard, WhyNow } from "@/components/goals/checkpoint-card";
import { SuggestionControls } from "@/components/insights/suggestion-controls";
import { WhyPanel } from "@/components/insights/why-panel";
import { CitationChip } from "@/components/memory-ui/citation-chip";
import { PanelError } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { cn } from "@/lib/utils";
import { api, describeError, type Insight, type InsightFeed, queryKeys, type SnoozeScope, type Suggestion, unwrap } from "@/lib/api";
import { fetchCheckpoints, fetchGoals, goalKeys } from "@/lib/goals";
import { formatWhen } from "@/lib/memory";
import {
  ANNOUNCE_KEY,
  bandBadge,
  cancelText,
  checkInGoal,
  fetchFeed,
  fetchScheduled,
  insightStatus,
  NEED_TEXT,
  SCHEDULED_KEY,
  SNOOZE_DURATIONS,
  snoozeText,
} from "@/lib/notifications";
import { RULE_TEXT } from "@/lib/suggestions";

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
    <form onSubmit={submit} className="flex flex-col gap-3 rounded-lg border bg-surface-sunken p-4">
      <fieldset className="flex flex-col gap-1.5">
        <legend className="mb-1 text-sm font-medium">Snooze what?</legend>
        {options.map((o) => (
          <label key={o.value} className="flex cursor-pointer items-center gap-2 text-sm">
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
        <Select id={`${id}-hours`} value={hours} onChange={(e) => setHours(Number(e.target.value))}
          className="h-9" wrapperClassName="w-36">
          {SNOOZE_DURATIONS.map((d) => (
            <option key={d.hours} value={d.hours}>
              {d.label}
            </option>
          ))}
        </Select>
        <Button type="submit" size="sm" variant="primary" disabled={snooze.isPending}>
          Snooze
        </Button>
      </div>
      {snooze.isError ? <p role="alert" className="text-sm text-destructive">{describeError(snooze.error)}</p> : null}
    </form>
  );
}

function InsightItem({
  insight,
  suggestion,
  goalIds,
  onEvidence,
}: {
  insight: Insight;
  suggestion: Suggestion | undefined;
  goalIds: ReadonlySet<string>;
  onEvidence: (target: EvidenceTarget) => void;
}) {
  const update = useFeedUpdate();
  const [menu, setMenu] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const status = insightStatus(insight);
  const live = insight.status !== "withdrawn";
  const band = bandBadge(suggestion?.delivery_band);
  // A check-in's topic names a goal, or a milestone of one: link to the goal when it is known.
  const topicId = checkInGoal(insight);
  const checkIn = insight.kind === "goal_checkin" ? (topicId && goalIds.has(topicId) ? topicId : null) : undefined;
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
      <article
        aria-labelledby={titleId}
        className={cn(
          "relative flex flex-col gap-2 py-3.5 pr-4 pl-9",
          insight.status === "unread" && "bg-primary-soft/40",
          insight.status === "withdrawn" && "opacity-75",
        )}
      >
        <span
          aria-hidden
          className={cn(
            "absolute top-5 left-4 size-2 rounded-full",
            insight.status === "unread" ? "bg-primary" : "border border-border",
          )}
        />
        <div className="flex flex-wrap items-center gap-2">
          {insight.kind === "identity_review" ? <Users aria-hidden className="size-4 text-muted-foreground" /> : null}
          <h4 id={titleId} className={insight.status === "unread" ? "text-sm font-semibold text-foreground" : "text-sm font-medium"}>
            {insight.title}
          </h4>
          <Badge tone={status.tone}>{status.text}</Badge>
          {band && insight.status !== "withdrawn" ? <Badge tone={band.tone}>{band.text}</Badge> : null}
          {insight.interrupt ? <Badge tone="neutral">Notified you</Badge> : null}
        </div>
        <p className="text-sm text-muted-foreground">
          {insight.body}
          {live && suggestion
            ? suggestion.citations.map((c, i) => (
                <CitationChip
                  key={`${c.evidence_kind}-${c.evidence_ref}`}
                  label={i + 1}
                  sourceType={c.evidence_kind === "calendar_event" ? "calendar" : null}
                  className="ml-1"
                  aria-label={`Citation ${i + 1}: ${c.label}`}
                  onClick={() => onEvidence({ kind: c.evidence_kind, ref: c.evidence_ref, label: `Citation ${i + 1}` })}
                />
              ))
            : null}
        </p>
        {live && suggestion ? <WhyNow>{suggestion.why_now}</WhyNow> : null}
        {live && checkIn !== undefined ? (
          <Link href={checkIn ? `/goals/${checkIn}#check-in` : "/goals"}
            className="flex w-fit items-center gap-1.5 text-sm font-medium text-primary underline-offset-4 hover:underline">
            <Target aria-hidden className="size-4" />
            {checkIn ? "Answer the check-in on the goal" : "Open your goals"}
          </Link>
        ) : null}
        {insight.kind === "identity_review" && insight.status !== "withdrawn" ? (
          <Link href="/people/review" className="w-fit text-sm font-medium text-primary underline-offset-4 hover:underline">
            Review possible duplicates
          </Link>
        ) : null}
        <p className="flex items-center gap-1 text-caption text-muted-foreground">
          {suggestion ? RULE_TEXT[suggestion.rule] : NEED_TEXT[insight.need_type]} · {formatWhen(insight.created_at)}
          {insight.read_at ? ` · read ${formatWhen(insight.read_at)}` : ""}
        </p>
        {insight.status !== "withdrawn" ? (
          <div className="flex flex-wrap gap-1">
            {insight.status === "unread" ? (
              <Button size="sm" variant="ghost" disabled={read.isPending} onClick={() => read.mutate()}>
                <CheckCheck aria-hidden />
                Mark as read
              </Button>
            ) : null}
            <Button size="sm" variant="ghost" aria-expanded={menu} aria-controls={`${titleId}-snooze`}
              onClick={() => setMenu((v) => !v)}>
              <BellOff aria-hidden />
              Snooze…
            </Button>
            {suggestion ? <WhyPanel suggestion={suggestion} onEvidence={onEvidence} /> : null}
          </div>
        ) : null}
        {live && suggestion ? <SuggestionControls suggestion={suggestion} /> : null}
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
    <section aria-labelledby="snoozes-title" className="flex flex-col gap-3">
      <h2 id="snoozes-title" className="flex items-center gap-2 text-h2">
        <BellOff aria-hidden className="size-5 text-muted-foreground" />
        Snoozed
      </h2>
      {snoozes.isPending ? <Skeleton className="h-14 w-full" /> : null}
      {snoozes.isError ? <PanelError error={snoozes.error} onRetry={() => void snoozes.refetch()} /> : null}
      {snoozes.isSuccess && snoozes.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing is snoozed.</p>
      ) : null}
      {snoozes.isSuccess && snoozes.data.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-lg border bg-card shadow-xs">
          {snoozes.data.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
              <span className="font-medium">{snoozeText(s, feed)}</span>
              <span className="flex items-center gap-1 text-small text-muted-foreground">
                <Clock aria-hidden className="size-3.5" />
                until {formatWhen(s.until)}
              </span>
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

/** Progress questions waiting for an answer (wireframe §21, §23; REQ-4.13-12): placed in the
 * feed's page so they are answered where suggestions are. */
function Checkpoints() {
  const checkpoints = useQuery({ queryKey: goalKeys.checkpoints(), queryFn: () => fetchCheckpoints() });
  if (checkpoints.isSuccess && checkpoints.data.length === 0) return null;
  return (
    <section aria-labelledby="checkpoints-title" className="flex flex-col gap-3">
      <h2 id="checkpoints-title" className="flex items-center gap-2 text-h2">
        <ListTodo aria-hidden className="size-5 text-muted-foreground" />
        Waiting for your answer
      </h2>
      {checkpoints.isPending ? <Skeleton className="h-24 w-full" /> : null}
      {checkpoints.isError ? (
        <PanelError error={checkpoints.error} onRetry={() => void checkpoints.refetch()} title="Progress questions couldn't load" />
      ) : null}
      {checkpoints.isSuccess ? (
        <div className="grid gap-3 md:grid-cols-2">
          {checkpoints.data.map((c) => (
            <CheckpointCard key={c.checkpoint.checkpoint_id} row={c} />
          ))}
        </div>
      ) : null}
    </section>
  );
}

/** What is scheduled to arrive, and what was not sent and why (REQ-4.16-04, -06; M3-13). */
function ComingUp({ suggestions }: { suggestions: ReadonlyMap<string, Suggestion> }) {
  const scheduled = useQuery({ queryKey: SCHEDULED_KEY, queryFn: fetchScheduled });
  const pending = (scheduled.data ?? []).filter((s) => s.status === "pending" && s.channel === "in_app");
  const cancelled = (scheduled.data ?? []).filter((s) => s.status === "cancelled").slice(0, 5);
  const title = (id: string) => suggestions.get(id)?.title ?? "A suggestion";
  return (
    <section aria-labelledby="coming-up-title" className="flex flex-col gap-3">
      <h2 id="coming-up-title" className="flex items-center gap-2 text-h2">
        <CalendarClock aria-hidden className="size-5 text-muted-foreground" />
        Coming up
      </h2>
      {scheduled.isPending ? <Skeleton className="h-14 w-full" /> : null}
      {scheduled.isError ? <PanelError error={scheduled.error} onRetry={() => void scheduled.refetch()} title="The schedule couldn't load" /> : null}
      {scheduled.isSuccess && pending.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing is scheduled. Each item is checked again before it is shown.</p>
      ) : null}
      {pending.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-lg border bg-card shadow-xs">
          {pending.map((s) => (
            <li key={s.notification_id} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
              <span className="font-medium">{title(s.suggestion_id)}</span>
              <span className="text-small text-muted-foreground">
                {s.interrupt ? "Notifies you" : "In your feed"} at {formatWhen(s.scheduled_for)}, if it still applies then
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {cancelled.length > 0 ? (
        <details className="text-sm">
          <summary className="w-fit cursor-pointer font-medium">Not sent ({cancelled.length})</summary>
          <ul className="mt-2 flex flex-col gap-1.5">
            {cancelled.map((s) => (
              <li key={s.notification_id}>
                <span className="font-medium">{title(s.suggestion_id)}</span>
                <span className="text-muted-foreground">: {cancelText(s)}</span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

/** Announces an item that arrived as an interruption while the page is open (M3-13). */
function Announcer({ items }: { items: readonly Insight[] }) {
  const id = useQuery<string | null>({ queryKey: ANNOUNCE_KEY, queryFn: () => null, staleTime: Infinity, enabled: false });
  const item = id.data ? items.find((n) => n.id === id.data) : undefined;
  return (
    <p role="status" aria-live="polite" className="sr-only">
      {item ? `New in your feed: ${item.title}` : ""}
    </p>
  );
}

/** "Today", "Yesterday" or the weekday and date, in the browser's time zone. */
function dayLabel(iso: string, now: number): { key: string; label: string } {
  const d = new Date(iso);
  const key = `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
  const today = new Date(now);
  const yesterday = new Date(now - 24 * 3600 * 1000);
  const same = (a: Date, b: Date) => a.toDateString() === b.toDateString();
  if (same(d, today)) return { key, label: "Today" };
  if (same(d, yesterday)) return { key, label: "Yesterday" };
  return { key, label: new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long" }).format(d) };
}

/** The insight feed (REQ-4.16-01, -05, -11): every delivered suggestion, its read state, and
 * snoozes by item, topic or kind. */
export function InsightsView() {
  const update = useFeedUpdate();
  const feed = useQuery({ queryKey: queryKeys.notifications, queryFn: fetchFeed });
  // Each feed item's suggestion: its band, citations, why now and controls (MVP 3, §23).
  const suggestions = useQuery({ queryKey: queryKeys.suggestions, queryFn: () => unwrap(api().GET("/api/v1/suggestions")) });
  const goals = useQuery({ queryKey: goalKeys.list, queryFn: fetchGoals });
  const [target, setTarget] = useState<EvidenceTarget | null>(null);
  const byId = new Map((suggestions.data ?? []).map((x) => [x.id, x] as const));
  const goalIds = new Set((goals.data ?? []).map((g) => g.goal.goal_id));
  const readAll = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/notifications/read-all")),
    onSuccess: () =>
      update((old) => ({
        items: old.items.map((n) => (n.status === "unread" ? { ...n, status: "read", read_at: new Date().toISOString() } : n)),
        unread: 0,
      })),
  });
  const items = feed.data?.items ?? [];
  const [now] = useState(() => Date.now());
  // Grouped by day, newest first, keeping the feed's own order inside each day.
  const days: { key: string; label: string; items: Insight[] }[] = [];
  for (const item of items) {
    const { key, label } = dayLabel(item.created_at, now);
    const last = days.at(-1);
    if (last && last.key === key) last.items.push(item);
    else days.push({ key, label, items: [item] });
  }
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Insights"
        description={
          <>
            Every suggestion you were shown, newest first, with why now and what it rests on. A snoozed item, topic
            or kind stays quiet until the snooze ends, then is checked again.{" "}
            <Link href="/suggestions" className="font-medium text-primary underline-offset-2 hover:underline">
              This session&apos;s suggestion
            </Link>
          </>
        }
      />
      <Announcer items={items} />
      <Checkpoints />
      <section aria-labelledby="feed-title" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="feed-title" className="text-h2">
            Feed
          </h2>
          {feed.isSuccess ? (
            <span className="rounded-full bg-muted px-2 py-0.5 text-caption font-medium text-muted-foreground tabular" role="status">
              {feed.data.unread === 0 ? "All read" : `${feed.data.unread} unread`}
            </span>
          ) : null}
          <Button size="sm" variant="outline" className="ml-auto" disabled={readAll.isPending || !feed.data?.unread}
            onClick={() => readAll.mutate()}>
            <CheckCheck aria-hidden />
            Mark all as read
          </Button>
        </div>
        {feed.isPending ? (
          <div className="flex flex-col gap-2" aria-hidden>
            <Skeleton className="h-20 w-full" />
            <Skeleton className="h-20 w-full" />
          </div>
        ) : null}
        {feed.isError ? <PanelError error={feed.error} onRetry={() => void feed.refetch()} /> : null}
        {feed.isSuccess && items.length === 0 ? (
          <EmptyState compact description="No insights yet. When a suggestion is shown, it is kept here." />
        ) : null}
        {items.length > 0 ? (
          <div className="flex flex-col gap-5">
            {days.map((day) => (
              <section key={day.key} aria-labelledby={`day-${day.key}`} className="flex flex-col gap-2">
                <h3 id={`day-${day.key}`} className="text-caption font-semibold tracking-[0.08em] text-muted-foreground uppercase">
                  {day.label}
                </h3>
                <Card className="overflow-hidden">
                  <ul className="flex flex-col divide-y">
                    {day.items.map((n) => (
                      <InsightItem key={n.id} insight={n} suggestion={n.suggestion_id ? byId.get(n.suggestion_id) : undefined}
                        goalIds={goalIds} onEvidence={setTarget} />
                    ))}
                  </ul>
                </Card>
              </section>
            ))}
          </div>
        ) : null}
        {readAll.isError ? <p role="alert" className="text-sm text-destructive">{describeError(readAll.error)}</p> : null}
        {suggestions.isError ? (
          <PanelError error={suggestions.error} onRetry={() => void suggestions.refetch()}
            title="Why now and the controls of each item couldn't load" />
        ) : null}
      </section>
      <ComingUp suggestions={byId} />
      <Snoozes feed={items} />
      <EvidenceDrawer target={target} onClose={() => setTarget(null)} />
    </div>
  );
}
