"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useId } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, describeError, queryKeys, type Source, type SourcePurpose, unwrap } from "@/lib/api";
import { PURPOSES, SOURCE_TYPES, connectionLabel, notUsableReason } from "@/lib/purposes";

function formatDate(value: string | null): string | null {
  if (!value) return null;
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value));
}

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
    <tr className="border-t align-top">
      <th scope="row" className="py-2 pr-4 text-left font-normal">
        <span id={labelId} className="font-medium">
          {purpose.label}
        </span>
        <span className="block text-xs text-muted-foreground">{purpose.description}</span>
      </th>
      <td className="py-2 pr-4">
        <label className="inline-flex items-center gap-2">
          <input
            type="checkbox"
            role="switch"
            aria-labelledby={labelId}
            aria-describedby={change.isError ? `${labelId}-error` : undefined}
            className="size-4 accent-primary"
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
      <td className="py-2 text-sm">
        {eligible ? (
          <Badge tone="good">In use</Badge>
        ) : (
          <span className="text-muted-foreground">Not used: {notUsableReason(source, purpose.id)}</span>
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
    <Card aria-labelledby={`source-${source.id}`}>
      <CardHeader>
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
      </CardHeader>
      <CardContent>
        <table className="w-full text-sm">
          <caption className="sr-only">What {type} may be used for</caption>
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th scope="col" className="pb-2 font-medium">
                Purpose
              </th>
              <th scope="col" className="pb-2 font-medium">
                Your choice
              </th>
              <th scope="col" className="pb-2 font-medium">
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
      </CardContent>
    </Card>
  );
}

export function SourcesView() {
  const sources = useQuery({
    queryKey: queryKeys.sources,
    queryFn: () => unwrap(api().GET("/api/v1/sources")),
  });
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Sources</h1>
        <p className="text-sm text-muted-foreground">
          Every source Autonoetic may read, and what each may be used for. &ldquo;Effective now&rdquo;
          is decided by the server from your choices, consents and the source&apos;s state.
        </p>
      </div>
      {sources.isPending ? <Pending label="Loading sources" /> : null}
      {sources.isError ? (
        <PanelError error={sources.error} onRetry={() => void sources.refetch()} title="Sources couldn't load" />
      ) : null}
      {sources.isSuccess
        ? sources.data.map((source) => <SourceCard key={source.id} source={source} />)
        : null}
      {sources.isSuccess && sources.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">No sources yet.</p>
      ) : null}
    </div>
  );
}
