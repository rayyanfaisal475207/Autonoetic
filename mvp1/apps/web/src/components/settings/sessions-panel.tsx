"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, describeError, queryKeys, unwrap } from "@/lib/api";

function when(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

export function SessionsPanel() {
  const queryClient = useQueryClient();
  const sessions = useQuery({
    queryKey: queryKeys.sessions,
    queryFn: () => unwrap(api().GET("/api/v1/sessions")),
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.sessions });
  const revoke = useMutation({
    mutationFn: (id: string) =>
      unwrap(api().POST("/api/v1/sessions/{session_id}/revoke", { params: { path: { session_id: id } } })),
    onSuccess: refresh,
  });
  const revokeOthers = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/sessions/revoke-others")),
    onSuccess: refresh,
  });

  if (sessions.isPending) return <Pending label="Loading sessions" />;
  if (sessions.isError) return <PanelError error={sessions.error} onRetry={() => void sessions.refetch()} />;
  const others = sessions.data.filter((s) => !s.current);
  const error = revoke.error ?? revokeOthers.error;

  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col divide-y rounded-md border">
        {sessions.data.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
            <div>
              <p className="flex items-center gap-2 font-medium">
                Signed in {when(s.created_at)}
                {s.current ? <Badge tone="good">This device</Badge> : null}
              </p>
              <p className="text-muted-foreground">
                Last active {when(s.last_seen_at)} · expires {when(s.expires_at)}
              </p>
            </div>
            {s.current ? null : (
              <Button
                variant="outline"
                size="sm"
                onClick={() => revoke.mutate(s.id)}
                disabled={revoke.isPending}
                aria-label={`Sign out the session from ${when(s.created_at)}`}
              >
                Sign out
              </Button>
            )}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="outline"
          onClick={() => revokeOthers.mutate()}
          disabled={others.length === 0 || revokeOthers.isPending}
        >
          Sign out all other sessions
        </Button>
        <span role="status" className="text-sm text-muted-foreground">
          {others.length === 0 ? "No other sessions." : `${others.length} other session${others.length === 1 ? "" : "s"}.`}
          {revokeOthers.isSuccess ? ` Signed out ${revokeOthers.data.revoked ?? 0}.` : null}
        </span>
      </div>
      {error ? <p role="alert" className="text-sm text-destructive">{describeError(error)}</p> : null}
    </div>
  );
}
