import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export type SyncState = "synced" | "syncing" | "pending" | "delayed" | "reconnect" | "stopped" | "error";

const DOT: Record<SyncState, string> = {
  synced: "bg-state-current",
  syncing: "bg-primary animate-pulse",
  pending: "bg-state-earlier",
  delayed: "bg-state-possible",
  reconnect: "bg-state-possible",
  stopped: "bg-state-excluded",
  error: "bg-state-conflict",
};

const WORD: Record<SyncState, string> = {
  synced: "Synced",
  syncing: "Syncing",
  pending: "Waiting for the first sync",
  delayed: "Delayed",
  reconnect: "Needs reconnect",
  stopped: "Stopped",
  error: "Can't sync",
};

/** A connector's status: a dot, a word, and when it last synced (plan §5.2). */
export function SyncStatus({
  state,
  label,
  lastSynced,
  className,
}: {
  state: SyncState;
  label?: ReactNode;
  lastSynced?: ReactNode;
  className?: string;
}) {
  return (
    <span className={cn("inline-flex flex-wrap items-center gap-x-2 gap-y-0.5 text-small", className)}>
      <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
        <span aria-hidden className={cn("size-2 rounded-full", DOT[state])} />
        {label ?? WORD[state]}
      </span>
      {lastSynced ? <span className="text-muted-foreground">{lastSynced}</span> : null}
    </span>
  );
}
