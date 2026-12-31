"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { api, describeError, queryKeys, type SyncStatus, unwrap } from "@/lib/api";

/** How far the source's current full read has got (REQ-4.2-08), in the user's words. */
export function progressText(sync: SyncStatus): string | null {
  const p = sync.progress;
  if (!p || p.runs === 0) return null;
  const stored = `${p.items_stored} item${p.items_stored === 1 ? "" : "s"} stored`;
  if (p.initial_complete) return `First sync complete · ${stored}`;
  return `First sync in progress · ${p.items_seen} read so far in ${p.runs} run${p.runs === 1 ? "" : "s"} · ${stored}`;
}

/**
 * A source's sync progress and the items it couldn't process (REQ-4.2-08, REQ-4.2-12), on any
 * connection card. Retry reads the source again in one full sync; Discard stops counting them.
 */
export function SyncHealth({ sourceId, sync }: { sourceId: string | null | undefined; sync: SyncStatus | null | undefined }) {
  const queryClient = useQueryClient();
  const path = { params: { path: { source_id: sourceId ?? "" } } };
  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.connections });
  const retry = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/sources/{source_id}/failures/retry", { ...path, body: {} })),
    onSuccess: refresh,
  });
  const discard = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/sources/{source_id}/failures/discard", { ...path, body: {} })),
    onSuccess: refresh,
  });
  if (!sourceId || !sync) return null;
  const progress = progressText(sync);
  const failed = sync.failed_items ?? 0;
  const error = retry.error ?? discard.error;
  if (!progress && failed === 0 && !error) return null;
  return (
    <div className="flex basis-full flex-col gap-1.5 text-small text-muted-foreground">
      {progress ? <span>{progress}</span> : null}
      {failed > 0 ? (
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Items that couldn't be processed">
          <span className="text-foreground">
            {failed} item{failed === 1 ? "" : "s"} couldn&apos;t be processed
          </span>
          <Button size="sm" variant="outline" onClick={() => retry.mutate()} disabled={retry.isPending || discard.isPending}>
            {retry.isPending ? "Retrying…" : "Retry"}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => discard.mutate()} disabled={retry.isPending || discard.isPending}>
            Discard
          </Button>
        </div>
      ) : null}
      {retry.isSuccess ? <span role="status">Reading the source again.</span> : null}
      {error ? <span role="alert" className="text-destructive">{describeError(error)}</span> : null}
    </div>
  );
}
