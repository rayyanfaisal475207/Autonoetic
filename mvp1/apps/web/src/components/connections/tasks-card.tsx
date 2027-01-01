"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { useGoogleRedirect } from "@/components/calendar/connection-card";
import { SourceTile } from "@/components/memory-ui/source";
import { PermissionTable } from "@/components/sources/sources-view";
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
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { SyncHealth } from "@/components/connections/sync-health";
import { api, ApiError, type Connection, describeError, queryKeys, unwrap } from "@/lib/api";
import { CONNECTIONS_PATH, rememberReturn } from "@/lib/drive";
import { navigateTo } from "@/lib/navigation";
import {
  selectableLists,
  type TasksDisconnectChoice,
  type TasksPart,
  taskListCounts,
  taskListView,
} from "@/lib/tasks";

const CHOICES: { value: TasksDisconnectChoice; label: string; help: string; done: string }[] = [
  {
    value: "stop_collection",
    label: "Stop collection",
    help: "Stop reading your lists. The tasks already read stay and are still used.",
    done: "Collection stopped. The tasks already read are still used.",
  },
  {
    value: "stop_and_exclude",
    label: "Stop and exclude",
    help: "Stop, keep the tasks already read, but never use them in answers, suggestions or plans.",
    done: "Collection stopped. The tasks already read are kept but won't be used.",
  },
  {
    value: "stop_and_delete",
    label: "Stop and delete",
    help: "Stop and delete every task Autonoetic read, then check that none is left. Your Google Tasks aren't touched. Its audit log keeps only IDs and hashes of what was deleted, no content.",
    done: "Collection stopped. Deleting the tasks Autonoetic read.",
  },
];

export function TasksCard({ connection }: { connection: Connection }) {
  const queryClient = useQueryClient();
  const ids = useId();
  const part = connection.tasks;
  const selectedNow = part.lists.filter((l) => l.selected).map((l) => l.list_id);
  const [lists, setLists] = useState<string[]>(selectedNow);
  const [disconnecting, setDisconnecting] = useState(false);
  const [choice, setChoice] = useState<TasksDisconnectChoice>("stop_collection");
  const connected = connection.status === "connected";
  const titleId = `tasks-${connection.id}`;
  const choosable = selectableLists(part);
  const collected = part.lists.filter((l) => l.source_id !== null);
  const collecting = collected.some((l) => l.selected);

  // Each selected list is a source with its own per-purpose permissions (SRS 4.2).
  const sources = useQuery({
    queryKey: queryKeys.sources,
    queryFn: () => unwrap(api().GET("/api/v1/sources")),
    enabled: collected.length > 0,
  });

  const replacePart = (next: TasksPart) =>
    queryClient.setQueryData<Connection[]>(queryKeys.connections, (all) =>
      all?.map((c) => (c.id === connection.id ? { ...c, tasks: next } : c)),
    );

  const reconnect = useGoogleRedirect(CONNECTIONS_PATH);
  const allow = useMutation({
    mutationFn: async () => {
      const out = await unwrap(api().POST("/api/v1/connections/google_tasks/start", { body: { account_id: connection.id } }));
      rememberReturn(CONNECTIONS_PATH);
      navigateTo(out.authorization_url);
      return out;
    },
  });
  const save = useMutation({
    mutationFn: () =>
      unwrap(api().PUT("/api/v1/connections/google_tasks/lists", { body: { account_id: connection.id, list_ids: lists } })),
    onSuccess: (out) => {
      replacePart(out);
      void queryClient.invalidateQueries({ queryKey: queryKeys.sources });
    },
  });
  const syncNow = useMutation({
    mutationFn: () =>
      unwrap(api().POST("/api/v1/connections/{account_id}/sync", { params: { path: { account_id: connection.id } } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.connections }),
  });
  const disconnect = useMutation({
    mutationFn: (picked: TasksDisconnectChoice) =>
      unwrap(api().POST("/api/v1/connections/google_tasks/disconnect", { body: { account_id: connection.id, choice: picked } })),
    onSuccess: (out) => {
      replacePart(out);
      setLists(out.lists.filter((l) => l.selected).map((l) => l.list_id));
      void queryClient.invalidateQueries({ queryKey: queryKeys.sources });
    },
  });

  const dirty = [...lists].sort().join() !== [...selectedNow].sort().join();
  const removed = selectedNow.filter((id) => !lists.includes(id));
  const added = lists.filter((id) => !selectedNow.includes(id));
  const notConfigured = allow.error instanceof ApiError && allow.error.code === "service_unavailable";
  const error = allow.error ?? save.error ?? syncNow.error ?? disconnect.error ?? reconnect.error;
  const chosen = CHOICES.find((c) => c.value === choice) ?? CHOICES[0]!;
  const lostTasks = connected && !part.granted && collected.some((l) => l.sync?.state === "reauth_required");

  return (
    <Card aria-labelledby={titleId}>
      <CardHeader className="flex-row items-start gap-4 border-b bg-surface-sunken/50">
        <SourceTile type="gtasks_list" className="size-11 rounded-xl [&_svg]:size-5" />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle id={titleId}>Google Tasks · {connection.display_email ?? "account"}</CardTitle>
            {collecting ? <Badge tone="good">Collecting</Badge> : null}
            {connection.status === "reauth_required" ? <Badge tone="warning">Reconnect needed</Badge> : null}
          </div>
          <CardDescription>
            Autonoetic reads only the task lists you choose, and never adds, changes, completes or deletes a task.
          </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-5 pt-5">
        {connection.status === "reauth_required" ? (
          <Alert variant="warning">
            <AlertTitle>Google access expired</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center gap-3">
              <span>Tasks syncing has stopped. The tasks already read and your lists are kept. Reconnect to continue.</span>
              <Button size="sm" onClick={() => reconnect.mutate(connection.id)} disabled={reconnect.isPending}>
                Reconnect
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}

        {connected && !part.granted ? (
          <div className="flex flex-col gap-3">
            {lostTasks ? (
              <Alert variant="warning">
                <AlertTitle>Google Tasks access not renewed</AlertTitle>
                <AlertDescription>You reconnected Google without allowing Tasks. The tasks already read and your lists are kept.</AlertDescription>
              </Alert>
            ) : null}
            <section
              aria-labelledby={`${titleId}-how`}
              className="flex flex-col gap-2 rounded-lg border-l-2 border-primary/40 bg-surface-sunken p-3 text-sm"
            >
              <h3 id={`${titleId}-how`} className="font-medium">
                How Google Tasks works here
              </h3>
              <p>{part.consent.text}</p>
              <ol className="ml-5 list-decimal text-muted-foreground">
                <li>Connect Google Tasks below. Google asks you to allow read-only access.</li>
                <li>Choose the task lists Autonoetic may read. Nothing is read before you do.</li>
              </ol>
            </section>
            <div>
              <Button onClick={() => allow.mutate()} disabled={allow.isPending}>
                {allow.isPending ? "Opening Google…" : lostTasks ? "Allow Google Tasks again" : "Connect Google Tasks"}
              </Button>
            </div>
          </div>
        ) : null}

        {connected && part.granted ? (
          <div className="flex flex-col gap-3">
            <fieldset className="flex flex-col gap-2 text-sm">
              <legend className="mb-1 font-medium">Task lists Autonoetic may read</legend>
              {choosable.length === 0 ? <p className="text-muted-foreground">Google Tasks listed no task lists.</p> : null}
              {choosable.map((list) => (
                <label key={list.list_id} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    className="size-4 accent-primary"
                    checked={lists.includes(list.list_id)}
                    onChange={(e) =>
                      setLists((c) => (e.target.checked ? [...c, list.list_id] : c.filter((id) => id !== list.list_id)))
                    }
                  />
                  <span className="font-medium">{list.title}</span>
                </label>
              ))}
              <div>
                <Button variant="outline" size="sm" onClick={() => allow.mutate()} disabled={allow.isPending}>
                  Refresh lists
                </Button>
              </div>
            </fieldset>
            {removed.length > 0 ? (
              <p className="text-sm text-muted-foreground">
                A list you clear stops being read when you save. The tasks already read from it stay usable; disconnect to
                exclude or delete them.
              </p>
            ) : null}
            {added.length > 0 ? (
              <div className="flex flex-col gap-2 rounded-lg border-l-2 border-primary/40 bg-surface-sunken p-3 text-sm">
                <p className="text-muted-foreground">When you save, this consent (v{part.consent.version}) is recorded:</p>
                <p>{part.consent.text}</p>
              </div>
            ) : null}
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
                {save.isPending ? "Saving…" : "Save task lists"}
              </Button>
              {collecting ? (
                <Button variant="outline" onClick={() => syncNow.mutate()} disabled={syncNow.isPending}>
                  Sync now
                </Button>
              ) : null}
              {collected.some((l) => l.retained_data === "usable") ? (
                <Button
                  variant="outline"
                  onClick={() => {
                    setChoice("stop_collection");
                    disconnect.reset();
                    setDisconnecting(true);
                  }}
                >
                  Disconnect Google Tasks
                </Button>
              ) : null}
            </div>
          </div>
        ) : null}

        <span role="status" aria-live="polite" className="text-sm text-muted-foreground">
          {save.isSuccess ? (save.data.lists.some((l) => l.selected) ? "Saved. Reading your lists now." : "Saved. No list is read.") : null}
          {syncNow.isSuccess ? "Checking for changes now." : null}
          {disconnect.isSuccess ? CHOICES.find((c) => c.value === disconnect.variables)?.done : null}
        </span>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {notConfigured ? "Google Tasks isn't set up on this server yet." : describeError(error)}
          </p>
        ) : null}

        {collected.map((list) => {
          const view = taskListView(list);
          const source = sources.data?.find((s) => s.id === list.source_id);
          const headingId = `${titleId}-${list.list_id}`;
          return (
            <section key={list.list_id} aria-labelledby={headingId} className="flex flex-col gap-2 rounded-lg bg-surface-sunken p-3 text-sm">
              <h3 id={headingId} className="font-medium">
                {list.title}
              </h3>
              <p className="flex flex-wrap items-center gap-2">
                <Badge tone={view.tone}>{view.text}</Badge>
                <span className="text-muted-foreground">{taskListCounts(list)}</span>
              </p>
              {view.detail ? <p className={view.tone === "bad" ? "text-destructive" : "text-muted-foreground"}>{view.detail}</p> : null}
              <SyncHealth sourceId={list.source_id} sync={list.sync} />
              {source ? (
                <details className="rounded-md border bg-card">
                  <summary className="cursor-pointer px-3 py-2 font-medium">What this list may be used for</summary>
                  <div className="overflow-x-auto border-t">
                    <PermissionTable source={source} caption={`What ${list.title} may be used for`} />
                  </div>
                </details>
              ) : null}
            </section>
          );
        })}
      </CardContent>

      <AlertDialog open={disconnecting} onOpenChange={setDisconnecting}>
        <AlertDialogContent>
          <AlertDialogTitle>Disconnect Google Tasks?</AlertDialogTitle>
          <AlertDialogDescription>
            Autonoetic stops reading your task lists. Choose what happens to the tasks already read. Google Calendar,
            Drive and Gmail aren&apos;t affected.
          </AlertDialogDescription>
          <fieldset className="flex flex-col gap-2 text-sm">
            <legend className="sr-only">What happens to the tasks already read</legend>
            {CHOICES.map((c) => (
              <label key={c.value} className="flex items-start gap-2">
                <input
                  type="radio"
                  name={`${ids}-tasks-disconnect`}
                  className="mt-0.5 size-4 accent-primary"
                  checked={choice === c.value}
                  onChange={() => setChoice(c.value)}
                />
                <span>
                  <span className="font-medium">{c.label}</span> — {c.help}
                </span>
              </label>
            ))}
          </fieldset>
          {choice === "stop_and_delete" ? (
            <p className="text-sm font-medium text-destructive">This can&apos;t be undone. Selecting a list again later reads it afresh.</p>
          ) : null}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction destructive={choice !== "stop_collection"} onClick={() => disconnect.mutate(choice)} disabled={disconnect.isPending}>
              {chosen.label}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}
