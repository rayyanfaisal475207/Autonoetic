"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SyncHealth } from "@/components/connections/sync-health";
import { SourceTile } from "@/components/memory-ui/source";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, type Connection, describeError, queryKeys, unwrap } from "@/lib/api";
import { relative, syncView } from "@/lib/calendar";
import { clearReturn, rememberReturn } from "@/lib/drive";
import { navigateTo } from "@/lib/navigation";

function date(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value));
}

/**
 * POST start/reauthorize, then send the browser to Google's consent screen. ``returnTo``: the
 * screen the user comes back to (the API's callback always returns to Calendar).
 */
export function useGoogleRedirect(returnTo?: string) {
  return useMutation({
    mutationFn: async (accountId?: string) => {
      const out = accountId
        ? await unwrap(
            api().POST("/api/v1/connections/{account_id}/reauthorize", { params: { path: { account_id: accountId } } }),
          )
        : await unwrap(api().POST("/api/v1/connections/google/start"));
      if (returnTo) rememberReturn(returnTo);
      else clearReturn();
      navigateTo(out.authorization_url);
      return out;
    },
  });
}

export function ConnectionCard({ connection }: { connection: Connection }) {
  const queryClient = useQueryClient();
  const selectedNow = connection.calendars.filter((c) => c.selected).map((c) => c.calendar_id);
  const [choice, setChoice] = useState<string[]>(selectedNow);
  const [disconnecting, setDisconnecting] = useState(false);
  const [disconnectChoice, setDisconnectChoice] = useState<"stop_collection" | "stop_and_exclude" | "stop_and_delete">(
    "stop_collection",
  );
  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.connections });
  const accountPath = { params: { path: { account_id: connection.id } } };
  const reconnect = useGoogleRedirect();
  const save = useMutation({
    mutationFn: () =>
      unwrap(api().PUT("/api/v1/connections/{account_id}/calendars", { ...accountPath, body: { calendar_ids: choice } })),
    onSuccess: (updated) => {
      queryClient.setQueryData<Connection[]>(queryKeys.connections, (list) =>
        list?.map((c) => (c.id === updated.id ? updated : c)),
      );
      void queryClient.invalidateQueries({ queryKey: ["calendar-events"] });
    },
  });
  const syncNow = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/connections/{account_id}/sync", accountPath)),
    onSuccess: refresh,
  });
  const disconnect = useMutation({
    mutationFn: () =>
      unwrap(api().POST("/api/v1/connections/{account_id}/disconnect", { ...accountPath, body: { choice: disconnectChoice } })),
    onSuccess: () => {
      void refresh();
      void queryClient.invalidateQueries({ queryKey: ["calendar-events"] });
      void queryClient.invalidateQueries({ queryKey: queryKeys.sources });
      void queryClient.invalidateQueries({ queryKey: queryKeys.deletions });
    },
  });

  const dirty = [...choice].sort().join() !== [...selectedNow].sort().join();
  const connected = connection.status === "connected";
  const error = save.error ?? syncNow.error ?? disconnect.error ?? reconnect.error;

  return (
    <Card aria-labelledby={`conn-${connection.id}`}>
      <CardHeader className="flex-row items-start gap-4 border-b bg-surface-sunken/50">
        <SourceTile type="calendar" className="size-11 rounded-xl [&_svg]:size-5" />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <CardTitle id={`conn-${connection.id}`}>Google Calendar · {connection.display_email ?? "account"}</CardTitle>
          {connected ? <Badge tone="good">Connected</Badge> : null}
          {connection.status === "reauth_required" ? <Badge tone="warning">Reconnect needed</Badge> : null}
          {connection.status === "disconnected" ? <Badge>Disconnected</Badge> : null}
        </div>
        <CardDescription>
          Read-only: Autonoetic never changes your calendars.
          {connected && connection.oauth_mode === "testing" && connection.reauth_by
            ? ` Reconnect by ${date(connection.reauth_by)}. While Autonoetic is in testing, Google ends its access every 7 days.`
            : ""}
        </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-5 pt-5">
        {connection.status === "reauth_required" ? (
          <Alert variant="warning">
            <AlertTitle>Google access expired</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center gap-3">
              <span>Syncing has stopped. What was synced is kept. Reconnect to continue.</span>
              <Button size="sm" onClick={() => reconnect.mutate(connection.id)} disabled={reconnect.isPending}>
                Reconnect
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}

        <fieldset className="flex flex-col gap-2" disabled={!connected}>
          <legend className="mb-1 text-caption font-semibold tracking-[0.08em] text-muted-foreground uppercase">Calendars to collect</legend>
          {connection.calendars.map((calendar) => {
            const view = syncView(calendar);
            const sync = calendar.sync;
            return (
              <div key={calendar.calendar_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border bg-card px-3 py-2.5 text-sm">
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    className="size-4 accent-primary"
                    checked={choice.includes(calendar.calendar_id)}
                    onChange={(e) =>
                      setChoice((c) =>
                        e.target.checked ? [...c, calendar.calendar_id] : c.filter((id) => id !== calendar.calendar_id),
                      )
                    }
                  />
                  <span className="font-medium">{calendar.display_name}</span>
                  {calendar.primary ? <span className="text-muted-foreground">(primary)</span> : null}
                </label>
                <Badge tone={view.tone}>{view.text}</Badge>
                {calendar.selected && sync ? (
                  <span className="text-muted-foreground">
                    {sync.events} event{sync.events === 1 ? "" : "s"}
                    {sync.last_success_at ? ` · synced ${relative(sync.last_success_at)}` : ""}
                    {sync.next_sync_at ? ` · next ${relative(sync.next_sync_at)}` : ""}
                  </span>
                ) : null}
                {calendar.selected ? <SyncHealth sourceId={calendar.source_id} sync={sync} /> : null}
              </div>
            );
          })}
        </fieldset>
        {connected ? (
          <div className="flex flex-col gap-2 rounded-lg border-l-2 border-primary/40 bg-surface-sunken p-3 text-sm">
            <p className="text-muted-foreground">
              For each calendar you select, this consent (v{connection.selection_consent.version}) is recorded:
            </p>
            <p>{connection.selection_consent.text}</p>
          </div>
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          {connected ? (
            <>
              <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
                {save.isPending ? "Saving…" : "Save choice"}
              </Button>
              <Button variant="outline" onClick={() => syncNow.mutate()} disabled={syncNow.isPending || selectedNow.length === 0}>
                Sync now
              </Button>
              <Button variant="outline" onClick={() => setDisconnecting(true)}>
                Disconnect
              </Button>
            </>
          ) : null}
          {connection.status === "disconnected" ? (
            <Button variant="outline" onClick={() => reconnect.mutate(connection.id)} disabled={reconnect.isPending}>
              Connect again
            </Button>
          ) : null}
          <span role="status" className="text-sm text-muted-foreground">
            {save.isSuccess ? "Saved. Newly selected calendars sync now." : null}
            {syncNow.isSuccess ? `Sync requested for ${syncNow.data.requested} calendar${syncNow.data.requested === 1 ? "" : "s"}.` : null}
          </span>
        </div>
        {error ? <p role="alert" className="text-sm text-destructive">{describeError(error)}</p> : null}
      </CardContent>
      <AlertDialog open={disconnecting} onOpenChange={setDisconnecting}>
        <AlertDialogContent>
          <AlertDialogTitle>Disconnect Google Calendar?</AlertDialogTitle>
          <AlertDialogDescription>
            Syncing stops and Google access is revoked. Choose what happens to what was already synced.
          </AlertDialogDescription>
          <fieldset className="flex flex-col gap-2 text-sm">
            <legend className="sr-only">What happens to synced events</legend>
            <label className="flex items-start gap-2">
              <input
                type="radio"
                name="disconnect-choice"
                className="mt-0.5 size-4 accent-primary"
                checked={disconnectChoice === "stop_collection"}
                onChange={() => setDisconnectChoice("stop_collection")}
              />
              <span>
                <span className="font-medium">Stop collection</span> — keep what&apos;s synced and keep using it
              </span>
            </label>
            <label className="flex items-start gap-2">
              <input
                type="radio"
                name="disconnect-choice"
                className="mt-0.5 size-4 accent-primary"
                checked={disconnectChoice === "stop_and_exclude"}
                onChange={() => setDisconnectChoice("stop_and_exclude")}
              />
              <span>
                <span className="font-medium">Stop and exclude</span> — keep it, but never use it
              </span>
            </label>
            <label className="flex items-start gap-2">
              <input
                type="radio"
                name="disconnect-choice"
                className="mt-0.5 size-4 accent-primary"
                checked={disconnectChoice === "stop_and_delete"}
                onChange={() => setDisconnectChoice("stop_and_delete")}
              />
              <span>
                <span className="font-medium">Stop and delete</span> — remove every synced event from Autonoetic
              </span>
            </label>
            {disconnectChoice === "stop_and_delete" ? (
              <p className="text-muted-foreground">
                Events stop being used at once, and you can&apos;t undo this. Autonoetic checks that none is left; you can
                follow it under Documents → Recent deletions. Its audit log keeps only IDs and hashes of what was deleted, no content.
              </p>
            ) : null}
          </fieldset>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction destructive onClick={() => disconnect.mutate()}>
              Disconnect
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}
