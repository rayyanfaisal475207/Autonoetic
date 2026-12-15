"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";

import { History as HistoryIcon, Sparkles, TrendingDown } from "lucide-react";

import { PanelError } from "@/components/panel-state";
import { SuggestionCard } from "@/components/suggestions/suggestion-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { api, describeError, queryKeys, unwrap } from "@/lib/api";
import { formatWhen } from "@/lib/memory";
import { MODE_TEXT, RULE_TEXT, statusText } from "@/lib/suggestions";

function Controls() {
  const queryClient = useQueryClient();
  const profile = useQuery({ queryKey: queryKeys.profile, queryFn: () => unwrap(api().GET("/api/v1/profile")) });
  const now = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/suggestions/suggest-now")),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.suggestion, data);
      void queryClient.invalidateQueries({ queryKey: queryKeys.suggestions });
    },
  });
  const fewer = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/suggestions/fewer")),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.profile }),
  });
  const mode = profile.data?.notification_mode;
  return (
    <div className="flex flex-col gap-3 rounded-xl border bg-surface-sunken/60 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="primary" disabled={now.isPending || mode === "off"} onClick={() => now.mutate()}>
          <Sparkles aria-hidden />
          Suggest now
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={fewer.isPending || mode === "off" || mode === "minimal"}
          onClick={() => fewer.mutate()}
        >
          <TrendingDown aria-hidden />
          Fewer suggestions
        </Button>
      </div>
      <p className="text-sm text-muted-foreground" role="status">
        {mode ? <>Mode: {MODE_TEXT[mode] ?? mode}. </> : null}
        <Link href="/settings" className="font-medium text-primary underline-offset-2 hover:underline">
          Change in Settings
        </Link>
        . &ldquo;Suggest now&rdquo; looks further ahead; it still only shows what passes every check.
      </p>
      {now.isError ? <p role="alert" className="text-sm text-destructive">{describeError(now.error)}</p> : null}
      {fewer.isError ? <p role="alert" className="text-sm text-destructive">{describeError(fewer.error)}</p> : null}
    </div>
  );
}

function History() {
  const history = useQuery({ queryKey: queryKeys.suggestions, queryFn: () => unwrap(api().GET("/api/v1/suggestions")) });
  return (
    <section aria-labelledby="history-title" className="flex flex-col gap-3">
      <h2 id="history-title" className="flex items-center gap-2 text-h2">
        <HistoryIcon aria-hidden className="size-5 text-muted-foreground" />
        History
      </h2>
      {history.isPending ? <Skeleton className="h-24 w-full" /> : null}
      {history.isError ? <PanelError error={history.error} onRetry={() => void history.refetch()} /> : null}
      {history.isSuccess && history.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">No suggestions yet.</p>
      ) : null}
      {history.isSuccess && history.data.length > 0 ? (
        <Card className="overflow-hidden">
        <ul className="flex flex-col divide-y">
          {history.data.map((s) => {
            const status = statusText(s);
            return (
              <li key={s.id} className="flex flex-col gap-1 px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium">{s.title}</span>
                  <Badge tone={status.tone}>{status.text}</Badge>
                </div>
                <p className="text-caption text-muted-foreground">
                  {RULE_TEXT[s.rule]} · shown {formatWhen(s.delivered_at)}
                  {s.requested ? " · you asked" : ""}
                  {s.status === "withdrawn" ? ` · ${s.body}` : ` · ${s.citations.length} cited`}
                </p>
              </li>
            );
          })}
        </ul>
        </Card>
      ) : null}
    </section>
  );
}

export function SuggestionsView() {
  return (
    <div className="mx-auto flex w-full max-w-[760px] flex-col gap-6">
      <PageHeader
        title="Suggestions"
        description="At most one suggestion per session, only when its evidence is current, allowed and agreed."
      />
      <SuggestionCard explainEmpty hero />
      <Controls />
      <History />
    </div>
  );
}
