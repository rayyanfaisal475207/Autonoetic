"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useId } from "react";

import { SourceTile } from "@/components/memory-ui/source";
import { StateBadge } from "@/components/memory-ui/state-badge";
import { PanelError } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { api, describeError, queryKeys, type Source, type SourcePurpose, unwrap } from "@/lib/api";
import { PURPOSES, SOURCE_TYPES, connectionLabel, notUsableReason } from "@/lib/purposes";

function formatDate(value: string | null): string | null {
  if (!value) return null;
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value));
}

/** A native checkbox drawn as a switch (role="switch" stays on the input). The off track is
 * outlined in the muted text colour, so it keeps 3:1 against the card. */
const SWITCH =
  "relative h-5 w-9 shrink-0 cursor-pointer appearance-none rounded-full border border-muted-foreground bg-card transition-colors " +
  "before:absolute before:top-[2px] before:left-[2px] before:size-3.5 before:rounded-full before:bg-muted-foreground before:transition-transform before:content-[''] " +
  "checked:border-primary checked:bg-primary checked:before:translate-x-4 checked:before:bg-primary-foreground " +
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-50";

function PermissionRow({ source, purpose }: { source: Source; purpose: (typeof PURPOSES)[number] }) {
  const queryClient = useQueryClient();
  const labelId = useId();
  const allowed = Boolean(source.permissions[purpose.id]);
  const eligible = Boolean(source.eligible[purpose.id]);
  const change = useMutation({
    mutationFn: (allow: boolean) => {
      const params = { path: { source_id: source.id, purpose: purpose.id as SourcePurpose } };
      return unwrap(
        allow
          ? api().POST("/api/v1/sources/{source_id}/permissions/{purpose}/allow", { params })
          : api().POST("/api/v1/sources/{source_id}/permissions/{purpose}/deny", { params }),
      );
    },
    onSuccess: (updated) => {
      // The API returns the source with its recomputed eligibility: show exactly that.
      queryClient.setQueryData<Source[]>(queryKeys.sources, (list) =>
        list?.map((s) => (s.id === updated.id ? updated : s)),
      );
    },
  });

  return (
    <tr className="border-t align-top transition-colors hover:bg-muted/40">
      <th scope="row" className="py-3 pr-4 pl-5 text-left font-normal">
        <span id={labelId} className="font-medium text-foreground">
          {purpose.label}
        </span>
        <span className="block text-caption text-muted-foreground">{purpose.description}</span>
      </th>
      <td className="py-3 pr-4">
        <label className="inline-flex items-center gap-2.5">
          <input
            type="checkbox"
            role="switch"
            aria-labelledby={labelId}
            aria-describedby={change.isError ? `${labelId}-error` : undefined}
            className={SWITCH}
            checked={allowed}
            disabled={change.isPending}
            onChange={(e) => change.mutate(e.target.checked)}
          />
          <span className="text-sm">{allowed ? "Allowed" : "Not allowed"}</span>
        </label>
        {change.isError ? (
          <p id={`${labelId}-error`} role="alert" className="mt-1 text-xs text-destructive">
            {describeError(change.error)}
          </p>
        ) : null}
      </td>
      <td className="py-3 pr-5 text-sm">
        {eligible ? (
          <StateBadge state="current">In use</StateBadge>
        ) : (
          <StateBadge state="excluded" className="whitespace-normal">
            Not used: {notUsableReason(source, purpose.id)}
          </StateBadge>
        )}
      </td>
    </tr>
  );
}

function SourceCard({ source }: { source: Source }) {
  const connection = connectionLabel(source.connection_status);
  const type = SOURCE_TYPES[source.source_type] ?? source.source_type;
  const started = formatDate(source.collection_started_at);
  return (
    <Card aria-labelledby={`source-${source.id}`} className="overflow-hidden">
      <CardHeader className="flex-row items-start gap-4 border-b bg-surface-sunken/50">
        <SourceTile type={source.source_type} className="size-11 rounded-xl [&_svg]:size-5" />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <CardTitle id={`source-${source.id}`}>
            {source.source_type === "upload" ? type : `${type} · ${source.display_name}`}
          </CardTitle>
          <Badge tone={connection.tone}>{connection.text}</Badge>
          {source.retained_data_policy === "excluded" ? <Badge tone="warning">Data excluded</Badge> : null}
        </div>
        <CardDescription>
          {started ? `Collecting since ${started}. ` : null}
          {source.source_type === "gcal_calendar" ? (
            <>
              Manage calendars and sync on the{" "}
              <Link href="/calendar" className="underline underline-offset-4">
                Calendar
              </Link>{" "}
              page.
            </>
          ) : null}
          {source.source_type === "upload" ? (
            <>
              Your files are on the{" "}
              <Link href="/documents" className="underline underline-offset-4">
                Documents
              </Link>{" "}
              page.
            </>
          ) : null}
        </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="overflow-x-auto p-0">
        <PermissionTable source={source} caption={`What ${type} may be used for`} />
      </CardContent>
    </Card>
  );
}

/** A source's per-purpose permissions (SRS 4.2): the user's choice and what the server decides
 * is effective now. Also shown for each selected Google Tasks list on Connections. */
export function PermissionTable({ source, caption }: { source: Source; caption: string }) {
  return (
    <table className="w-full min-w-[34rem] text-sm">
      <caption className="sr-only">{caption}</caption>
      <thead>
        <tr className="text-left text-caption text-muted-foreground">
          <th scope="col" className="py-2 pl-5 font-medium">
            Purpose
          </th>
          <th scope="col" className="py-2 font-medium">
            Your choice
          </th>
          <th scope="col" className="py-2 pr-5 font-medium">
            Effective now
          </th>
        </tr>
      </thead>
      <tbody>
        {PURPOSES.map((purpose) => (
          <PermissionRow key={purpose.id} source={source} purpose={purpose} />
        ))}
      </tbody>
    </table>
  );
}

export function SourcesView() {
  const sources = useQuery({
    queryKey: queryKeys.sources,
    queryFn: () => unwrap(api().GET("/api/v1/sources")),
  });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Sources"
        description={
          <>
            Every source Autonoetic may read, and what each may be used for. &ldquo;Effective now&rdquo; is decided by
            the server from your choices, consents and the source&apos;s state.
          </>
        }
      />
      <div aria-label="Legend" role="note" className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg bg-surface-sunken px-4 py-3 text-small text-muted-foreground">
        <span className="flex items-center gap-2">
          <StateBadge state="current">In use</StateBadge> the server uses it for this now
        </span>
        <span className="flex items-center gap-2">
          <StateBadge state="excluded">Not used</StateBadge> with the reason, in words
        </span>
      </div>
      {sources.isPending ? (
        <div className="flex flex-col gap-3" aria-hidden>
          <Skeleton className="h-56 w-full" />
          <Skeleton className="h-56 w-full" />
        </div>
      ) : null}
      {sources.isError ? (
        <PanelError error={sources.error} onRetry={() => void sources.refetch()} title="Sources couldn't load" />
      ) : null}
      {sources.isSuccess
        ? sources.data.map((source) => <SourceCard key={source.id} source={source} />)
        : null}
      {sources.isSuccess && sources.data.length === 0 ? (
        <EmptyState compact description="No sources yet." />
      ) : null}
    </div>
  );
}
