"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, BrainCircuit, Check, CircleUserRound, Clock, History, Pin, Search, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { InfoTypeBadge } from "@/components/memory/info-type";
import { Remembered } from "@/components/memory/remembered";
import { factState, versionState } from "@/components/memory-ui/fact-state";
import { SourceIcon } from "@/components/memory-ui/source";
import { type MemoryState, StateBadge } from "@/components/memory-ui/state-badge";
import { PanelError } from "@/components/panel-state";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { api, describeError, type Fact, queryKeys, unwrap } from "@/lib/api";
import {
  basis,
  currentVersion,
  factTitle,
  formatWhen,
  infoTypeLabel,
  isUncertain,
  needsAttention,
  versionStatus,
} from "@/lib/memory";
import { cn } from "@/lib/utils";

function Insights({ facts, pending }: { facts: Fact[]; pending: number }) {
  const known = facts.filter((f) => currentVersion(f)).length;
  const attention = facts.filter(needsAttention).length + pending;
  const stale = facts.filter((f) => {
    const v = currentVersion(f);
    return v && versionStatus(v).text === "May be out of date";
  }).length;
  const cards = [
    { label: "Things I know", value: known, icon: BrainCircuit, tint: "bg-primary-soft text-primary" },
    { label: "Need your attention", value: attention, icon: AlertCircle, tint: "bg-state-possible-soft text-state-possible" },
    { label: "May be out of date", value: stale, icon: History, tint: "bg-state-earlier-soft text-state-earlier" },
  ];
  return (
    <section aria-label="Insights" className="grid gap-3 sm:grid-cols-3">
      {cards.map((card) => (
        <div key={card.label} className="flex items-center gap-4 rounded-lg border bg-card p-4 shadow-xs">
          <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-lg", card.tint)}>
            <card.icon aria-hidden className="size-5" />
          </span>
          <div className="flex flex-col">
            <p className="font-serif text-[1.625rem] leading-tight font-semibold tabular">{card.value}</p>
            <p className="text-small text-muted-foreground">{card.label}</p>
          </div>
        </div>
      ))}
    </section>
  );
}

/** One fact as a row of the dense table: the whole row opens the detail page. */
function FactRow({ fact }: { fact: Fact }) {
  const current = currentVersion(fact);
  const disputed = fact.versions.filter((v) => v.claim_status === "disputed");
  const shown = current ?? disputed[0] ?? fact.versions.at(-1);
  if (!shown) return null;
  const state = versionState(shown);
  const value =
    !current && disputed.length > 1 ? disputed.map((v) => v.value_display).join(" or ") : shown.value_display;
  const how = basis(shown);
  return (
    <li className="group relative grid gap-x-4 gap-y-1.5 px-4 py-3 transition-colors hover:bg-muted/60 md:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)_minmax(0,13rem)] md:items-center">
      <div className="flex min-w-0 flex-col gap-0.5">
        <Link
          href={`/memory/${fact.id}`}
          className="truncate font-medium text-foreground after:absolute after:inset-0 after:content-['']"
        >
          {factTitle(fact)}
        </Link>
        <span className="flex items-center gap-1.5 text-caption text-muted-foreground">
          <SourceIcon type={shown.created_by === "user" ? "correction" : "document"} className="size-3.5" />
          {how}
        </span>
      </div>
      <span className={cn("min-w-0 text-sm", state.state === "earlier" ? "text-muted-foreground" : "text-foreground")}>{value}</span>
      <span className="flex flex-wrap items-center gap-1 md:justify-end">
        <InfoTypeBadge infoType={shown.info_type} />
        {isUncertain(shown) ? <Badge tone="warning">Uncertain</Badge> : null}
        {fact.pinned ? (
          <Badge tone="primary">
            <Pin aria-hidden />
            Pinned
          </Badge>
        ) : null}
        <StateBadge state={state.state}>{state.text}</StateBadge>
      </span>
    </li>
  );
}

const STATE_FILTERS: { value: MemoryState | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "current", label: "Current" },
  { value: "earlier", label: "Earlier" },
  { value: "possible", label: "Possible" },
  { value: "conflict", label: "Sources disagree" },
];

function shownVersion(fact: Fact) {
  return currentVersion(fact) ?? fact.versions.find((v) => v.claim_status === "disputed") ?? fact.versions.at(-1);
}

function Confirmations() {
  const queryClient = useQueryClient();
  const queue = useQuery({ queryKey: queryKeys.confirmations, queryFn: () => unwrap(api().GET("/api/v1/memory/confirmations")) });
  const decide = useMutation({
    mutationFn: ({ id, confirm }: { id: string; confirm: boolean }) =>
      unwrap(
        confirm
          ? api().POST("/api/v1/memory/confirmations/{proposal_id}/confirm", { params: { path: { proposal_id: id } } })
          : api().POST("/api/v1/memory/confirmations/{proposal_id}/reject", { params: { path: { proposal_id: id } } }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.confirmations });
      void queryClient.invalidateQueries({ queryKey: queryKeys.facts });
      void queryClient.invalidateQueries({ queryKey: queryKeys.commitments });
    },
  });
  return (
    <section aria-labelledby="confirm-title" className="flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <h2 id="confirm-title" className="text-h2">
          Waiting for your confirmation
        </h2>
        {queue.data?.length ? (
          <Badge tone="warning" shape="pill" className="tabular">
            {queue.data.length}
          </Badge>
        ) : null}
      </div>
      {queue.isPending ? <Skeleton className="h-20 w-full" /> : null}
      {queue.isError ? <PanelError error={queue.error} onRetry={() => void queue.refetch()} /> : null}
      {queue.isSuccess && queue.data.length === 0 ? (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Check aria-hidden className="size-4 text-state-current" />
          Nothing to confirm.
        </p>
      ) : null}
      {queue.isSuccess && queue.data.length > 0 ? (
        <ul className="grid gap-3 md:grid-cols-2">
          {queue.data.map((item) => (
            <li key={item.proposal_id} className="flex flex-col gap-3 rounded-lg border border-state-possible/30 bg-card p-4 shadow-xs">
              <div className="flex flex-col gap-1.5">
                <StateBadge state="possible">
                  {item.kind === "claim" ? "Fact" : item.kind === "commitment" ? "Commitment" : "Goal"} · needs you
                </StateBadge>
                <p className="text-sm font-medium text-foreground">{item.summary}</p>
              </div>
              {item.evidence ? (
                <figure className="flex flex-col gap-1 border-l-2 border-evidence/50 pl-3">
                  <figcaption className="flex items-center gap-1.5 text-caption text-muted-foreground">
                    <SourceIcon type="document" className="size-3.5" />
                    From {item.evidence.document_title} (version {item.evidence.version_no})
                  </figcaption>
                  <blockquote className="font-serif text-[0.875rem] leading-snug text-foreground">“{item.evidence.quote}”</blockquote>
                </figure>
              ) : null}
              <div className="mt-auto flex gap-2">
                <Button size="sm" variant="primary" disabled={decide.isPending} aria-label={`Confirm: ${item.summary}`}
                  onClick={() => decide.mutate({ id: item.proposal_id, confirm: true })}>
                  <Check aria-hidden />
                  Confirm
                </Button>
                <Button size="sm" variant="outline" disabled={decide.isPending} aria-label={`Reject: ${item.summary}`}
                  onClick={() => decide.mutate({ id: item.proposal_id, confirm: false })}>
                  <X aria-hidden />
                  Reject
                </Button>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {decide.isError ? <p role="alert" className="text-sm text-destructive">{describeError(decide.error)}</p> : null}
    </section>
  );
}

function Commitments() {
  const list = useQuery({ queryKey: queryKeys.commitments, queryFn: () => unwrap(api().GET("/api/v1/memory/commitments")) });
  return (
    <section aria-labelledby="commitments-title" className="flex flex-col gap-3">
      <h2 id="commitments-title" className="text-h2">
        Commitments
      </h2>
      {list.isPending ? <Skeleton className="h-16 w-full" /> : null}
      {list.isError ? <PanelError error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.isSuccess && list.data.length === 0 ? <p className="text-sm text-muted-foreground">No commitments found.</p> : null}
      {list.isSuccess && list.data.length > 0 ? (
        <Card>
          <ul className="flex flex-col divide-y">
            {list.data.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-sm">
                {c.owner ? (
                  <Avatar name={c.owner.name} size="sm" />
                ) : (
                  <CircleUserRound aria-hidden className="size-6 text-state-possible" />
                )}
                <span className="font-medium">{c.description}</span>
                <span className="flex items-center gap-1 text-small text-muted-foreground">
                  {c.owner ? c.owner.name : "owner unclear"}
                  {c.due_at || c.due_date ? <Clock aria-hidden className="ml-1 size-3.5" /> : null}
                  {c.due_at ? ` due ${formatWhen(c.due_at)}` : c.due_date ? ` due ${c.due_date}` : ""}
                </span>
                {c.confirmation === "confirmed" ? (
                  <StateBadge state="current" className="ml-auto">
                    Confirmed
                  </StateBadge>
                ) : (
                  <StateBadge state="possible" className="ml-auto">
                    Not confirmed yet
                  </StateBadge>
                )}
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </section>
  );
}

export function MemoryView() {
  const facts = useQuery({ queryKey: queryKeys.facts, queryFn: () => unwrap(api().GET("/api/v1/memory/facts")) });
  const queue = useQuery({ queryKey: queryKeys.confirmations, queryFn: () => unwrap(api().GET("/api/v1/memory/confirmations")) });
  const [search, setSearch] = useState("");
  const [state, setState] = useState<MemoryState | "all">("all");
  const [type, setType] = useState("all");
  const needle = search.trim().toLowerCase();
  const all = facts.data ?? [];
  const types = [...new Set(all.map((f) => shownVersion(f)?.info_type).filter((t): t is string => Boolean(t)))];
  const shown = all.filter(
    (f) =>
      (!needle || `${factTitle(f)} ${f.versions.map((v) => v.value_display).join(" ")}`.toLowerCase().includes(needle)) &&
      (state === "all" || factState(f) === state) &&
      (type === "all" || shownVersion(f)?.info_type === type),
  );
  const filtered = state !== "all" || type !== "all";
  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Memory"
        description="What Autonoetic knows, how it knows it and its history. Open a fact to correct or delete it."
      />
      {facts.isSuccess ? <Insights facts={facts.data} pending={queue.data?.length ?? 0} /> : null}
      <section aria-labelledby="facts-title" className="flex flex-col gap-3">
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="facts-title" className="text-h2">
              Facts
              {facts.isSuccess ? <span className="ml-2 text-sm font-normal text-muted-foreground tabular">{shown.length}</span> : null}
            </h2>
            <div className="flex flex-wrap items-end gap-2">
              <div className="flex flex-col gap-1">
                <Label htmlFor="fact-search" className="sr-only">
                  Search facts
                </Label>
                <span className="relative">
                  <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    id="fact-search"
                    type="search"
                    placeholder="Search facts…"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    className="w-64 pl-9"
                  />
                </span>
              </div>
              {types.length > 1 ? (
                <div className="flex flex-col gap-1">
                  <Label htmlFor="fact-type" className="sr-only">
                    Kind of information
                  </Label>
                  <Select id="fact-type" value={type} onChange={(e) => setType(e.target.value)} wrapperClassName="w-44">
                    <option value="all">All kinds</option>
                    {types.map((t) => (
                      <option key={t} value={t}>
                        {infoTypeLabel(t)?.label ?? t}
                      </option>
                    ))}
                  </Select>
                </div>
              ) : null}
            </div>
          </div>
          {facts.isSuccess && facts.data.length > 0 ? (
            <div role="group" aria-label="Filter by state" className="flex flex-wrap gap-1.5">
              {STATE_FILTERS.map((f) => (
                <button
                  key={f.value}
                  type="button"
                  aria-pressed={state === f.value}
                  onClick={() => setState(f.value)}
                  className={cn(
                    "inline-flex h-7 items-center rounded-full border px-3 text-small font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                    state === f.value
                      ? "border-primary/30 bg-primary-soft text-primary-soft-foreground"
                      : "bg-card text-muted-foreground hover:bg-muted hover:text-foreground",
                  )}
                >
                  {f.label}
                </button>
              ))}
            </div>
          ) : null}
        </div>
        {facts.isPending ? (
          <div className="flex flex-col gap-2" aria-hidden>
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-14 w-full" />
            ))}
          </div>
        ) : null}
        {facts.isError ? <PanelError error={facts.error} onRetry={() => void facts.refetch()} title="Facts couldn't load" /> : null}
        {facts.isSuccess && facts.data.length === 0 ? (
          <EmptyState
            illustration="memory"
            title="No facts yet"
            description="Nothing yet. Facts appear here after your documents are read."
            action={
              <Link href="/documents" className="text-sm font-medium text-primary underline-offset-4 hover:underline">
                Upload a document
              </Link>
            }
          />
        ) : null}
        {facts.isSuccess && facts.data.length > 0 && shown.length === 0 ? (
          <p className="rounded-lg border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
            {needle ? <>No facts match “{search}”.</> : filtered ? "No facts match these filters." : null}
          </p>
        ) : null}
        {shown.length > 0 ? (
          <Card className="overflow-hidden">
            <div
              aria-hidden
              className="hidden grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)_minmax(0,13rem)] gap-x-4 border-b bg-surface-sunken px-4 py-2 text-caption font-medium text-muted-foreground md:grid"
            >
              <span>Fact and source</span>
              <span>Value</span>
              <span className="text-right">Kind and state</span>
            </div>
            <ul className="flex flex-col divide-y">
              {shown.map((fact) => (
                <FactRow key={fact.id} fact={fact} />
              ))}
            </ul>
          </Card>
        ) : null}
      </section>
      <Confirmations />
      <Commitments />
      <Remembered />
    </div>
  );
}
