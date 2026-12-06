"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { InfoTypeBadge } from "@/components/memory/info-type";
import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, describeError, type Fact, queryKeys, unwrap } from "@/lib/api";
import {
  basis,
  currentVersion,
  factTitle,
  formatWhen,
  isUncertain,
  needsAttention,
  versionStatus,
} from "@/lib/memory";

function Insights({ facts, pending }: { facts: Fact[]; pending: number }) {
  const known = facts.filter((f) => currentVersion(f)).length;
  const attention = facts.filter(needsAttention).length + pending;
  const stale = facts.filter((f) => {
    const v = currentVersion(f);
    return v && versionStatus(v).text === "May be out of date";
  }).length;
  const cards = [
    { label: "Things I know", value: known },
    { label: "Need your attention", value: attention },
    { label: "May be out of date", value: stale },
  ];
  return (
    <section aria-label="Insights" className="grid gap-3 sm:grid-cols-3">
      {cards.map((card) => (
        <div key={card.label} className="rounded-md border p-4">
          <p className="text-2xl font-semibold">{card.value}</p>
          <p className="text-sm text-muted-foreground">{card.label}</p>
        </div>
      ))}
    </section>
  );
}

function FactRow({ fact }: { fact: Fact }) {
  const current = currentVersion(fact);
  const disputed = fact.versions.filter((v) => v.claim_status === "disputed");
  const shown = current ?? disputed[0] ?? fact.versions.at(-1);
  if (!shown) return null;
  const status = versionStatus(shown);
  const value =
    !current && disputed.length > 1 ? disputed.map((v) => v.value_display).join(" or ") : shown.value_display;
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
      <Link href={`/memory/${fact.id}`} className="font-medium underline-offset-4 hover:underline">
        {factTitle(fact)}
      </Link>
      <span className="text-sm">{value}</span>
      <span className="text-xs text-muted-foreground">{basis(shown)}</span>
      <span className="ml-auto flex flex-wrap items-center gap-1">
        <InfoTypeBadge infoType={shown.info_type} />
        {isUncertain(shown) ? <Badge tone="warning">Uncertain</Badge> : null}
        {fact.pinned ? <Badge>Pinned</Badge> : null}
        <Badge tone={status.tone}>{status.text}</Badge>
      </span>
    </li>
  );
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
    <section aria-labelledby="confirm-title" className="flex flex-col gap-2">
      <h2 id="confirm-title" className="text-base font-semibold">
        Waiting for your confirmation
      </h2>
      {queue.isPending ? <Pending label="Loading" /> : null}
      {queue.isError ? <PanelError error={queue.error} onRetry={() => void queue.refetch()} /> : null}
      {queue.isSuccess && queue.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing to confirm.</p>
      ) : null}
      {queue.isSuccess && queue.data.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-md border">
          {queue.data.map((item) => (
            <li key={item.proposal_id} className="flex flex-col gap-2 px-4 py-3">
              <p className="text-sm">
                <span className="font-medium">{item.kind === "claim" ? "Fact" : item.kind === "commitment" ? "Commitment" : "Goal"}: </span>
                {item.summary}
              </p>
              {item.evidence ? (
                <p className="text-xs text-muted-foreground">
                  From {item.evidence.document_title} (version {item.evidence.version_no}): “{item.evidence.quote}”
                </p>
              ) : null}
              <div className="flex gap-2">
                <Button size="sm" disabled={decide.isPending} aria-label={`Confirm: ${item.summary}`}
                  onClick={() => decide.mutate({ id: item.proposal_id, confirm: true })}>
                  Confirm
                </Button>
                <Button size="sm" variant="outline" disabled={decide.isPending} aria-label={`Reject: ${item.summary}`}
                  onClick={() => decide.mutate({ id: item.proposal_id, confirm: false })}>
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
    <section aria-labelledby="commitments-title" className="flex flex-col gap-2">
      <h2 id="commitments-title" className="text-base font-semibold">
        Commitments
      </h2>
      {list.isPending ? <Pending label="Loading commitments" /> : null}
      {list.isError ? <PanelError error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.isSuccess && list.data.length === 0 ? <p className="text-sm text-muted-foreground">No commitments found.</p> : null}
      {list.isSuccess && list.data.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-md border">
          {list.data.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-sm">
              <span className="font-medium">{c.description}</span>
              <span className="text-muted-foreground">
                {c.owner ? c.owner.name : "owner unclear"}
                {c.due_at ? ` · due ${formatWhen(c.due_at)}` : c.due_date ? ` · due ${c.due_date}` : ""}
              </span>
              <Badge tone={c.confirmation === "confirmed" ? "good" : "neutral"} className="ml-auto">
                {c.confirmation === "confirmed" ? "Confirmed" : "Not confirmed yet"}
              </Badge>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

export function MemoryView() {
  const facts = useQuery({ queryKey: queryKeys.facts, queryFn: () => unwrap(api().GET("/api/v1/memory/facts")) });
  const queue = useQuery({ queryKey: queryKeys.confirmations, queryFn: () => unwrap(api().GET("/api/v1/memory/confirmations")) });
  const [search, setSearch] = useState("");
  const needle = search.trim().toLowerCase();
  const shown = (facts.data ?? []).filter(
    (f) => !needle || `${factTitle(f)} ${f.versions.map((v) => v.value_display).join(" ")}`.toLowerCase().includes(needle),
  );
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Memory</h1>
        <p className="text-sm text-muted-foreground">
          What Autonoetic knows, how it knows it and its history. Open a fact to correct or delete it.
        </p>
      </div>
      {facts.isSuccess ? <Insights facts={facts.data} pending={queue.data?.length ?? 0} /> : null}
      <section aria-labelledby="facts-title" className="flex flex-col gap-2">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 id="facts-title" className="text-base font-semibold">
            Facts
          </h2>
          <div className="flex flex-col gap-1">
            <Label htmlFor="fact-search">Search facts</Label>
            <Input id="fact-search" type="search" value={search} onChange={(e) => setSearch(e.target.value)} className="w-64" />
          </div>
        </div>
        {facts.isPending ? <Pending label="Loading facts" /> : null}
        {facts.isError ? <PanelError error={facts.error} onRetry={() => void facts.refetch()} title="Facts couldn't load" /> : null}
        {facts.isSuccess && facts.data.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing yet. Facts appear here after your documents are read.</p>
        ) : null}
        {facts.isSuccess && facts.data.length > 0 && shown.length === 0 ? (
          <p className="text-sm text-muted-foreground">No facts match “{search}”.</p>
        ) : null}
        {shown.length > 0 ? (
          <ul className="flex flex-col divide-y rounded-md border">
            {shown.map((fact) => (
              <FactRow key={fact.id} fact={fact} />
            ))}
          </ul>
        ) : null}
      </section>
      <Confirmations />
      <Commitments />
    </div>
  );
}
