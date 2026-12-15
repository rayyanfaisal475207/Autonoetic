"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  ArrowUpRight,
  CalendarClock,
  CircleCheck,
  CircleDashed,
  GitCompareArrows,
  HardDrive,
  ListChecks,
  Mail,
  MessageSquare,
  Plug,
  Sparkles,
  UserRoundSearch,
  Waypoints,
  CalendarDays,
  FileText,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";

import { PrepareMe } from "@/components/briefs/prepare-me";
import { StateBadge, type MemoryState } from "@/components/memory-ui/state-badge";
import { SyncStatus, type SyncState } from "@/components/memory-ui/sync-status";
import { PanelError } from "@/components/panel-state";
import { askHref } from "@/components/shell/command-palette";
import { SuggestionCard } from "@/components/suggestions/suggestion-card";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type CalendarEvent, type Connection, type Fact, fetchMe, queryKeys, unwrap } from "@/lib/api";
import { syncView } from "@/lib/calendar";
import { dueText, fetchCommitments } from "@/lib/commitments";
import { gmailView } from "@/lib/gmail";
import { currentVersion, factTitle, isUncertain } from "@/lib/memory";
import { useReviewCounts } from "@/lib/review-counts";
import { cn } from "@/lib/utils";

/** "Good morning" / "Good afternoon" / "Good evening" in the user's time zone. */
export function greeting(timeZone?: string, now: Date = new Date()): string {
  let hour = now.getHours();
  try {
    hour = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone }).format(now));
  } catch {
    // an unknown zone: the browser's own hour
  }
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function ApiStatus() {
  const health = useQuery({
    queryKey: queryKeys.health,
    queryFn: () => unwrap(api().GET("/api/v1/health")),
  });
  if (health.isPending) return <Skeleton className="h-4 w-48" />;
  if (health.isError) return <PanelError error={health.error} onRetry={() => void health.refetch()} title="API unreachable" />;
  return (
    <p className="inline-flex items-center gap-2 text-small text-muted-foreground" role="status">
      <span aria-hidden className="size-1.5 rounded-full bg-state-current" />
      API {health.data.status} · version {health.data.version} · {health.data.environment}
    </p>
  );
}

/** The big Ask bar: opens Chat with the question in its composer. Nothing is sent from Home. */
function AskBar() {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    if (question.trim()) router.push(askHref(question));
  }
  return (
    <form onSubmit={submit} role="search" aria-label="Ask Autonoetic" className="relative">
      <label htmlFor="home-ask" className="sr-only">
        Ask about your documents, calendar and email
      </label>
      <MessageSquare aria-hidden className="pointer-events-none absolute left-5 top-1/2 size-5 -translate-y-1/2 text-primary" />
      <input
        id="home-ask"
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        placeholder="Ask about your documents, calendar and email…"
        autoComplete="off"
        className="h-14 w-full rounded-xl border border-input bg-card pl-13 pr-28 text-[0.9375rem] shadow-sm transition-[border-color,box-shadow] placeholder:text-muted-foreground hover:border-primary/40 focus-visible:border-ring focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring/40"
      />
      <Button type="submit" className="absolute right-2 top-1/2 -translate-y-1/2" disabled={!question.trim()}>
        Ask
        <ArrowRight aria-hidden className="size-4" />
      </Button>
    </form>
  );
}

/** A Home card: icon, title, a link to the full page, and its body. */
function HomeCard({
  icon: Icon,
  title,
  href,
  linkText,
  className,
  children,
}: {
  icon: LucideIcon;
  title: string;
  href?: string;
  linkText?: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <Card className={cn("flex flex-col", className)}>
      <div className="flex items-center gap-3 px-5 pb-3 pt-4">
        <span className="inline-flex size-8 items-center justify-center rounded-md bg-primary-soft text-primary">
          <Icon aria-hidden className="size-4" />
        </span>
        <h2 className="text-h3 font-semibold">{title}</h2>
        {href ? (
          <Link href={href} className="ml-auto inline-flex items-center gap-1 text-small font-medium text-primary hover:underline">
            {linkText ?? "Open"}
            <ArrowUpRight aria-hidden className="size-3.5" />
          </Link>
        ) : null}
      </div>
      <div className="flex flex-1 flex-col px-5 pb-5">{children}</div>
    </Card>
  );
}

function Rows({ count = 3 }: { count?: number }) {
  return (
    <div className="flex flex-col gap-3" aria-hidden>
      {Array.from({ length: count }, (_, i) => (
        <Skeleton key={i} className="h-9 w-full" />
      ))}
    </div>
  );
}

function Quiet({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted-foreground">{children}</p>;
}

function startOfToday(): Date {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

function eventStart(event: CalendarEvent): Date {
  if (event.all_day && event.start_date) return new Date(`${event.start_date}T00:00:00`);
  return new Date(event.start_at ?? event.original_start_at ?? 0);
}

function when(event: CalendarEvent, timeZone: string): string {
  const start = eventStart(event);
  const day = new Intl.DateTimeFormat("en-CA", { timeZone }).format(start);
  const today = new Intl.DateTimeFormat("en-CA", { timeZone }).format(new Date());
  const tomorrow = new Intl.DateTimeFormat("en-CA", { timeZone }).format(new Date(Date.now() + 864e5));
  const dayText =
    day === today
      ? "Today"
      : day === tomorrow
        ? "Tomorrow"
        : new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "short", timeZone }).format(start);
  if (event.all_day) return `${dayText} · all day`;
  const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZone }).format(start);
  return `${dayText} · ${time}`;
}

function NextMeeting({ timeZone }: { timeZone: string }) {
  const range = useMemo(() => {
    const start = startOfToday();
    return { start: start.toISOString(), end: new Date(start.getTime() + 7 * 864e5).toISOString() };
  }, []);
  const events = useQuery({
    queryKey: queryKeys.events(range.start, range.end),
    queryFn: () => unwrap(api().GET("/api/v1/calendar/events", { params: { query: range } })),
  });
  const [now] = useState(() => Date.now());
  const next = events.data
    ?.filter((e) => e.status !== "cancelled" && (e.all_day || eventStart(e).getTime() >= now - 15 * 60_000))
    .sort((a, b) => eventStart(a).getTime() - eventStart(b).getTime())[0];
  return (
    <HomeCard icon={CalendarClock} title="Next meeting" href="/briefs" linkText="Briefs">
      {events.isPending ? <Rows count={2} /> : null}
      {events.isError ? <PanelError error={events.error} onRetry={() => void events.refetch()} title="Meetings couldn't load" /> : null}
      {events.isSuccess && !next ? <Quiet>No meetings in the next 7 days from your selected calendars.</Quiet> : null}
      {next ? (
        <div className="flex flex-1 flex-col gap-3">
          <div className="flex flex-col gap-1">
            <p className="text-caption font-medium uppercase tracking-[0.06em] text-primary tabular">{when(next, timeZone)}</p>
            <p className="font-serif text-[1.25rem] font-semibold leading-snug">{next.title ?? "Untitled event"}</p>
            <p className="inline-flex items-center gap-1.5 text-small text-muted-foreground">
              <CalendarDays aria-hidden className="size-3.5 text-source-calendar" />
              {next.calendar}
              {next.location ? ` · ${next.location}` : ""}
            </p>
          </div>
          <div className="mt-auto">
            <PrepareMe eventId={next.id} label={`Prepare me for ${next.title ?? "this event"}`} variant="default" />
          </div>
        </div>
      ) : null}
    </HomeCard>
  );
}

function ReviewRow({ href, icon: Icon, label, value, text }: { href: string; icon: LucideIcon; label: string; value: number; text: string }) {
  return (
    <li>
      <Link
        href={href}
        className="group flex items-center gap-3 rounded-md px-2 py-2 -mx-2 transition-colors hover:bg-accent"
      >
        <Icon aria-hidden className="size-4 text-muted-foreground group-hover:text-foreground" />
        <span className="flex-1 text-sm">{label}</span>
        <span className="text-small text-muted-foreground tabular">{text}</span>
        <span
          aria-hidden
          className={cn(
            "inline-flex h-6 min-w-6 items-center justify-center rounded-full px-1.5 text-caption font-semibold tabular",
            value > 0 ? "bg-primary-soft text-primary-soft-foreground" : "bg-muted text-muted-foreground",
          )}
        >
          {value}
        </span>
      </Link>
    </li>
  );
}

function NeedsReview() {
  const counts = useReviewCounts();
  const known = [counts.conflicts, counts.identity, counts.ownerUnclear].some((c) => c !== undefined);
  const total = (counts.conflicts ?? 0) + (counts.identity ?? 0) + (counts.ownerUnclear ?? 0);
  return (
    <HomeCard icon={Sparkles} title="Needs your review">
      {!known ? <Rows count={3} /> : null}
      {known && total === 0 ? <Quiet>Nothing needs your review. Conflicts, possible duplicates and unclear owners appear here.</Quiet> : null}
      {known && total > 0 ? (
        <ul className="flex flex-col">
          {counts.conflicts !== undefined ? (
            <ReviewRow href="/conflicts" icon={GitCompareArrows} label="Sources disagree" value={counts.conflicts} text={`${counts.conflicts} open`} />
          ) : null}
          {counts.identity !== undefined ? (
            <ReviewRow href="/people/review" icon={UserRoundSearch} label="Possible duplicates" value={counts.identity} text={`${counts.identity} waiting`} />
          ) : null}
          {counts.ownerUnclear !== undefined ? (
            <ReviewRow href="/commitments" icon={ListChecks} label="Owner unclear" value={counts.ownerUnclear} text={`${counts.ownerUnclear} to confirm`} />
          ) : null}
        </ul>
      ) : null}
    </HomeCard>
  );
}

function dueTone(c: { due_at: string | null; due_date: string | null }): "overdue" | "soon" | "later" {
  const due = c.due_at ? new Date(c.due_at) : c.due_date ? new Date(`${c.due_date}T23:59:59`) : null;
  if (!due) return "later";
  const hours = (due.getTime() - Date.now()) / 3_600_000;
  if (hours < 0) return "overdue";
  if (hours < 72) return "soon";
  return "later";
}

/** "Wed 16 Dec, 17:00" or "Wed 16 Dec": a due date without the year, in the user's zone. */
function shortDue(c: { due_at: string | null; due_date: string | null }, timeZone: string): string {
  if (c.due_at) {
    return new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone })
      .format(new Date(c.due_at))
      .replace(/^(\p{L}+),/u, "$1");
  }
  if (c.due_date) {
    const [y, m, d] = c.due_date.split("-").map(Number);
    return new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" })
      .format(new Date(Date.UTC(y!, m! - 1, d!)))
      .replace(/^(\p{L}+),/u, "$1");
  }
  return dueText(c, timeZone);
}

function CommitmentsDue({ timeZone }: { timeZone: string }) {
  const list = useQuery({
    queryKey: queryKeys.commitmentList("mine", "open"),
    queryFn: () => fetchCommitments("mine", "open"),
  });
  const due = (list.data ?? [])
    .filter((c) => c.due_at || c.due_date)
    .sort((a, b) => (a.due_at ?? a.due_date ?? "").localeCompare(b.due_at ?? b.due_date ?? ""))
    .slice(0, 4);
  return (
    <HomeCard icon={ListChecks} title="Commitments due soon" href="/commitments" linkText="All">
      {list.isPending ? <Rows count={3} /> : null}
      {list.isError ? <PanelError error={list.error} onRetry={() => void list.refetch()} title="Commitments couldn't load" /> : null}
      {list.isSuccess && due.length === 0 ? <Quiet>None of your open commitments has a due date.</Quiet> : null}
      {due.length > 0 ? (
        <ul className="flex flex-col divide-y">
          {due.map((c) => {
            const tone = dueTone(c);
            return (
              <li key={c.id} className="flex items-start gap-3 py-2.5 first:pt-0 last:pb-0">
                <CircleDashed aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                <span className="flex min-w-0 flex-1 flex-col items-start gap-1">
                  <span className="text-sm">{c.description}</span>
                  <span
                    className={cn(
                      "rounded-sm px-1.5 py-0.5 text-caption font-medium tabular",
                      tone === "overdue" && "bg-state-conflict-soft text-state-conflict",
                      tone === "soon" && "bg-state-possible-soft text-state-possible",
                      tone === "later" && "bg-muted text-muted-foreground",
                    )}
                  >
                    {tone === "overdue" ? "Overdue · " : "Due "}
                    {shortDue(c, timeZone)}
                  </span>
                </span>
              </li>
            );
          })}
        </ul>
      ) : null}
    </HomeCard>
  );
}

function factState(fact: Fact): MemoryState {
  if (fact.group_status === "disputed") return "conflict";
  const version = currentVersion(fact);
  if (!version) return fact.versions.some((v) => v.claim_status === "pending_verification") ? "possible" : "earlier";
  return isUncertain(version) ? "possible" : "current";
}

function latest(fact: Fact): string {
  return fact.versions.map((v) => v.evidence_time).sort().at(-1) ?? "";
}

function RecentlyLearned() {
  const facts = useQuery({ queryKey: queryKeys.facts, queryFn: () => unwrap(api().GET("/api/v1/memory/facts")) });
  const recent = [...(facts.data ?? [])].sort((a, b) => latest(b).localeCompare(latest(a))).slice(0, 5);
  return (
    <HomeCard icon={Waypoints} title="Recently learned" href="/memory" linkText="Memory" className="md:col-span-2 xl:col-span-2">
      {facts.isPending ? <Rows count={4} /> : null}
      {facts.isError ? <PanelError error={facts.error} onRetry={() => void facts.refetch()} title="Memory couldn't load" /> : null}
      {facts.isSuccess && recent.length === 0 ? <Quiet>Nothing learned yet. Facts appear after your documents are read.</Quiet> : null}
      {recent.length > 0 ? (
        <ul className="flex flex-col divide-y">
          {recent.map((fact) => {
            const version = currentVersion(fact) ?? fact.versions.at(-1);
            return (
              <li key={fact.id} className="flex flex-col gap-1 py-2.5 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:gap-3">
                <Link href={`/memory/${fact.id}`} className="min-w-0 text-sm font-medium hover:text-primary hover:underline sm:flex-1">
                  {factTitle(fact)}
                </Link>
                <span className="flex items-center justify-between gap-3 sm:justify-end">
                  <span className="text-sm text-muted-foreground">{version?.value_display ?? "—"}</span>
                  <StateBadge state={factState(fact)} />
                </span>
              </li>
            );
          })}
        </ul>
      ) : null}
    </HomeCard>
  );
}

function toSync(tone: string, busy: boolean): SyncState {
  if (busy) return "syncing";
  if (tone === "good") return "synced";
  if (tone === "warning") return "delayed";
  if (tone === "bad") return "error";
  return "stopped";
}

function SourceRow({ icon: Icon, tint, name, href, children }: { icon: LucideIcon; tint: string; name: string; href: string; children: ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0">
      <Icon aria-hidden className={cn("size-4 shrink-0", tint)} />
      <Link href={href} className="w-28 shrink-0 text-sm font-medium hover:text-primary hover:underline">
        {name}
      </Link>
      <span className="min-w-0 flex-1 text-right">{children}</span>
    </li>
  );
}

function calendarStatus(connections: Connection[]): ReactNode {
  const selected = connections.flatMap((c) => c.calendars.filter((cal) => cal.selected));
  if (selected.length === 0) return <SyncStatus state="stopped" label="Not connected" />;
  const view = syncView(selected[0]!);
  return <SyncStatus state={toSync(view.tone, view.busy)} label={view.text} />;
}

function gmailStatus(connections: Connection[]): ReactNode {
  const part = connections.find((c) => c.gmail?.granted)?.gmail;
  if (!part) return <SyncStatus state="stopped" label="Not connected" />;
  const view = gmailView(part);
  return <SyncStatus state={toSync(view.tone, view.busy)} label={view.text} />;
}

function driveStatus(connections: Connection[]): ReactNode {
  const account = connections.find((c) => c.drive_granted);
  if (!account) return <SyncStatus state="stopped" label="Not connected" />;
  const files = account.drive_files.filter((f) => f.selected).length;
  return <SyncStatus state={files ? "synced" : "pending"} label={files === 1 ? "1 file picked" : `${files} files picked`} />;
}

function SourcesCard() {
  const connections = useQuery({ queryKey: queryKeys.connections, queryFn: () => unwrap(api().GET("/api/v1/connections")) });
  const documents = useQuery({ queryKey: queryKeys.documents, queryFn: () => unwrap(api().GET("/api/v1/documents")) });
  const pending = connections.isPending || documents.isPending;
  const error = connections.error ?? documents.error;
  return (
    <HomeCard icon={Plug} title="Sources" href="/connections" linkText="Connections">
      {pending && !error ? <Rows count={4} /> : null}
      {error ? (
        <PanelError
          error={error}
          onRetry={() => {
            void connections.refetch();
            void documents.refetch();
          }}
          title="Sources couldn't load"
        />
      ) : null}
      {connections.isSuccess && documents.isSuccess ? (
        <ul className="flex flex-col divide-y">
          <SourceRow icon={FileText} tint="text-source-document" name="Documents" href="/documents">
            <span className="text-small text-muted-foreground tabular">
              {documents.data.length === 1 ? "1 document" : `${documents.data.length} documents`}
            </span>
          </SourceRow>
          <SourceRow icon={CalendarDays} tint="text-source-calendar" name="Calendar" href="/calendar">
            {calendarStatus(connections.data)}
          </SourceRow>
          <SourceRow icon={Mail} tint="text-source-email" name="Gmail" href="/connections">
            {gmailStatus(connections.data)}
          </SourceRow>
          <SourceRow icon={HardDrive} tint="text-source-drive" name="Google Drive" href="/connections">
            {driveStatus(connections.data)}
          </SourceRow>
        </ul>
      ) : null}
    </HomeCard>
  );
}

/** For a new account: the three steps to a first grounded answer (plan §7.2). */
function Onboarding() {
  const documents = useQuery({ queryKey: queryKeys.documents, queryFn: () => unwrap(api().GET("/api/v1/documents")) });
  const connections = useQuery({ queryKey: queryKeys.connections, queryFn: () => unwrap(api().GET("/api/v1/connections")) });
  const sessions = useQuery({ queryKey: queryKeys.chatSessions, queryFn: () => unwrap(api().GET("/api/v1/chat/sessions")) });
  if (!documents.isSuccess || !connections.isSuccess || !sessions.isSuccess) return null;
  const steps = [
    { done: documents.data.length > 0, label: "Upload a document", href: "/documents", hint: "PDF, DOCX, TXT or an email" },
    {
      done: connections.data.some((c) => c.calendars.some((cal) => cal.selected) || c.gmail?.granted || c.drive_granted),
      label: "Connect Calendar or Gmail",
      href: "/calendar",
      hint: "Read-only; you choose what is read",
    },
    { done: sessions.data.length > 0, label: "Ask your first question", href: "/chat", hint: "Every answer cites its source" },
  ];
  if (steps.every((s) => s.done)) return null;
  const done = steps.filter((s) => s.done).length;
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 border-b bg-surface-sunken px-5 py-3">
        <h2 className="text-h3 font-semibold">Get started</h2>
        <span className="text-small text-muted-foreground tabular">
          {done} of {steps.length} done
        </span>
      </div>
      <ol className="grid gap-px bg-border sm:grid-cols-3">
        {steps.map((step, index) => (
          <li key={step.label} className="bg-card">
            <Link href={step.href} className="group flex h-full items-start gap-3 p-5 transition-colors hover:bg-accent/60">
              {step.done ? (
                <CircleCheck aria-hidden className="mt-0.5 size-5 shrink-0 text-state-current" />
              ) : (
                <span aria-hidden className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-full border-2 border-primary/40 text-[0.6875rem] font-semibold text-primary">
                  {index + 1}
                </span>
              )}
              <span className="flex flex-col gap-0.5">
                <span className={cn("text-sm font-medium", step.done ? "text-muted-foreground" : "group-hover:text-primary")}>
                  {step.label}
                  {step.done ? <span className="sr-only"> (done)</span> : null}
                </span>
                <span className="text-small text-muted-foreground">{step.hint}</span>
              </span>
            </Link>
          </li>
        ))}
      </ol>
    </Card>
  );
}

/** Home, "Today" (redesign plan §7.2): what matters now, from existing endpoints only. */
export function Overview() {
  const me = useQuery({ queryKey: queryKeys.me, queryFn: fetchMe });
  const timeZone = me.data?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
  const today = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long", timeZone }).format(new Date());
  return (
    <div className="flex flex-col gap-8">
      <header className="flex flex-col gap-2">
        <p className="text-caption font-medium uppercase tracking-[0.08em] text-muted-foreground">{today}</p>
        <h1 className="text-display text-balance">
          {me.data ? `${greeting(timeZone)}, ${me.data.display_name}` : greeting(timeZone)}
        </h1>
        <ApiStatus />
      </header>
      <AskBar />
      <SuggestionCard />
      <Onboarding />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <NextMeeting timeZone={timeZone} />
        <NeedsReview />
        <CommitmentsDue timeZone={timeZone} />
        <RecentlyLearned />
        <SourcesCard />
      </div>
    </div>
  );
}
