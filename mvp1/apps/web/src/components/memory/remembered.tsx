"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { InfoTypeBadge } from "@/components/memory/info-type";
import { PanelError } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { api, queryKeys, unwrap } from "@/lib/api";
import { formatWhen } from "@/lib/memory";
import { ITEM_KINDS, type ItemKind, PERIODS, type Period, periodRange } from "@/lib/remembered";

/**
 * Everything the assistant remembers (REQ-4.11-01): facts, preferences, interests, observations
 * and a line per document, filtered by kind, by the source it came from and by period. The
 * server filters, so a long memory is never all loaded to be filtered here.
 */
export function Remembered() {
  const [kind, setKind] = useState<ItemKind | "all">("all");
  const [sourceId, setSourceId] = useState("");
  const [period, setPeriod] = useState<Period>("all");
  const sources = useQuery({ queryKey: queryKeys.sources, queryFn: () => unwrap(api().GET("/api/v1/sources")) });
  const range = periodRange(period, new Date());
  const items = useQuery({
    queryKey: [...queryKeys.memoryItems, kind, sourceId, period],
    queryFn: () =>
      unwrap(
        api().GET("/api/v1/memory/items", {
          params: {
            query: {
              kind: kind === "all" ? undefined : [kind],
              source_id: sourceId || undefined,
              since: range.since,
              until: range.until,
            },
          },
        }),
      ),
  });

  return (
    <section aria-labelledby="remembered-title" className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 id="remembered-title" className="text-lg font-semibold">
          Everything remembered
        </h2>
        <p className="text-sm text-muted-foreground">Facts, preferences, interests, observations and what each document gave.</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="remembered-kind">Kind</Label>
          <Select id="remembered-kind" value={kind} onChange={(e) => setKind(e.target.value as ItemKind | "all")}>
            <option value="all">All kinds</option>
            {ITEM_KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="remembered-source">Source</Label>
          <Select id="remembered-source" value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
            <option value="">All sources</option>
            {(sources.data ?? []).map((s) => (
              <option key={s.id} value={s.id}>
                {s.display_name}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="remembered-period">Period</Label>
          <Select id="remembered-period" value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
            {PERIODS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </Select>
        </div>
      </div>
      {items.isPending ? <Skeleton className="h-24 w-full" aria-hidden /> : null}
      {items.isError ? <PanelError error={items.error} onRetry={() => void items.refetch()} title="Memory couldn't load" /> : null}
      {items.isSuccess && items.data.length === 0 ? (
        <p className="rounded-lg border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
          Nothing remembered matches these filters.
        </p>
      ) : null}
      {items.isSuccess && items.data.length > 0 ? (
        <Card className="overflow-hidden">
          <ul className="flex flex-col divide-y" aria-label="Remembered items">
            {items.data.map((item) => {
              const label = ITEM_KINDS.find((k) => k.value === item.kind)?.label ?? item.kind;
              const text = item.fact_id ? (
                <Link href={`/memory/${item.fact_id}`} className="font-medium text-foreground underline-offset-4 hover:underline">
                  {item.text}
                </Link>
              ) : (
                <span className="font-medium text-foreground">{item.text}</span>
              );
              return (
                <li key={`${item.kind}:${item.id}`} className="flex flex-col gap-1 px-4 py-3 text-sm">
                  <span className="min-w-0 break-words">{text}</span>
                  <span className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
                    <Badge tone="neutral">{label}</Badge>
                    {item.info_type && item.kind !== "document_summary" ? <InfoTypeBadge infoType={item.info_type} /> : null}
                    <span>{item.sources?.length ? item.sources.map((s) => s.name).join(", ") : "From you or your activity"}</span>
                    <span>{formatWhen(item.at)}</span>
                  </span>
                </li>
              );
            })}
          </ul>
        </Card>
      ) : null}
    </section>
  );
}
