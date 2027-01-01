"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { useGoogleRedirect } from "@/components/calendar/connection-card";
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
import { SourceTile } from "@/components/memory-ui/source";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { SyncHealth } from "@/components/connections/sync-health";
import { api, ApiError, type Connection, describeError, queryKeys, unwrap } from "@/lib/api";
import {
  type AuthorityTag,
  CONNECTIONS_PATH,
  type DriveDisconnectChoice,
  type DriveFile,
  driveFileView,
  fileType,
  openPicker,
  PickerError,
  rememberReturn,
  syncLine,
} from "@/lib/drive";
import { navigateTo } from "@/lib/navigation";

const CHOICES: { value: DriveDisconnectChoice; label: string; help: string; action: string; done: string }[] = [
  {
    value: "stop_collection",
    label: "Stop collection",
    help: "Stop following changes. What was read stays and is still used.",
    action: "Stop collection",
    done: "Collection stopped. What was read is still used.",
  },
  {
    value: "stop_and_exclude",
    label: "Stop and exclude",
    help: "Stop, keep what was read, but never use it in answers or briefs.",
    action: "Stop and exclude",
    done: "Collection stopped. What was read is kept but won't be used.",
  },
  {
    value: "stop_and_delete",
    label: "Stop and delete",
    help: "Stop and delete every copy and version from Autonoetic, then check that none is left. Your files in Google Drive aren't touched. Its audit log keeps only IDs and hashes of what was deleted, no content.",
    action: "Stop and delete",
    done: "Collection stopped. Deleting what was read: each file shows when it's gone.",
  },
];

/** A Drive file that collection can still stop for (not already stopped or deleted). */
function stoppable(file: DriveFile): boolean {
  return file.selected && file.retained_data === "usable";
}

function describe(error: unknown): string {
  if (error instanceof PickerError) return error.message;
  return describeError(error);
}

interface Target {
  title: string;
  sourceIds?: string[];
}

export function DriveCard({ connection }: { connection: Connection }) {
  const queryClient = useQueryClient();
  const ids = useId();
  const [tag, setTag] = useState<AuthorityTag>("normal");
  const [target, setTarget] = useState<Target | null>(null);
  const [choice, setChoice] = useState<DriveDisconnectChoice>("stop_collection");
  const connected = connection.status === "connected";
  const files = connection.drive_files;
  const titleId = `drive-${connection.id}`;

  const replaceFiles = (list: DriveFile[]) =>
    queryClient.setQueryData<Connection[]>(queryKeys.connections, (all) =>
      all?.map((c) => (c.id === connection.id ? { ...c, drive_files: list } : c)),
    );

  const reconnect = useGoogleRedirect(CONNECTIONS_PATH);
  const allow = useMutation({
    mutationFn: async () => {
      const out = await unwrap(api().POST("/api/v1/connections/google_drive/start", { body: { account_id: connection.id } }));
      rememberReturn(CONNECTIONS_PATH);
      navigateTo(out.authorization_url);
      return out;
    },
  });
  const config = useQuery({
    queryKey: ["drive-picker", connection.id],
    queryFn: () =>
      unwrap(api().GET("/api/v1/connections/drive/picker", { params: { query: { account_id: connection.id } } })),
    enabled: connected && connection.drive_granted,
  });
  const pick = useMutation({
    mutationFn: async () => {
      if (!config.data) throw new PickerError("failed", "The file picker isn't ready yet. Try again in a moment.");
      const docs = await openPicker(config.data, connection.display_email);
      if (docs === null || docs.length === 0) return { picked: 0 }; // cancelled, or nothing chosen
      const out = await unwrap(
        api().POST("/api/v1/connections/drive/picker", {
          body: { account_id: connection.id, file_ids: docs.map((d) => d.id), authority_tag: tag },
        }),
      );
      replaceFiles(out.files);
      return { picked: docs.length };
    },
  });
  const syncNow = useMutation({
    mutationFn: () =>
      unwrap(api().POST("/api/v1/connections/{account_id}/sync", { params: { path: { account_id: connection.id } } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.connections }),
  });
  const disconnect = useMutation({
    mutationFn: (request: { choice: DriveDisconnectChoice; sourceIds?: string[] }) =>
      unwrap(
        api().POST("/api/v1/connections/google_drive/disconnect", {
          body: {
            account_id: connection.id,
            choice: request.choice,
            ...(request.sourceIds ? { source_ids: request.sourceIds } : {}),
          },
        }),
      ),
    onSuccess: (out) => {
      replaceFiles(out.files);
      void queryClient.invalidateQueries({ queryKey: queryKeys.sources });
      void queryClient.invalidateQueries({ queryKey: queryKeys.documents });
    },
  });

  const open = (next: Target) => {
    setChoice("stop_collection");
    disconnect.reset();
    setTarget(next);
  };
  const confirm = () => {
    if (!target) return;
    disconnect.mutate({ choice, sourceIds: target.sourceIds });
  };
  const pickerUnavailable = config.data && !config.data.available;
  const notConfigured = allow.error instanceof ApiError && allow.error.code === "service_unavailable";
  const error = allow.error ?? pick.error ?? syncNow.error ?? disconnect.error ?? reconnect.error;
  const chosen = CHOICES.find((c) => c.value === choice) ?? CHOICES[0]!;
  const anyStoppable = files.some(stoppable);

  return (
    <Card aria-labelledby={titleId}>
      <CardHeader className="flex-row items-start gap-4 border-b bg-surface-sunken/50">
        <SourceTile type="drive" className="size-11 rounded-xl [&_svg]:size-5" />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <CardTitle id={titleId}>Google Drive · {connection.display_email ?? "account"}</CardTitle>
          {connected && connection.drive_granted ? <Badge tone="good">Allowed</Badge> : null}
          {connected && !connection.drive_granted ? <Badge>Not allowed yet</Badge> : null}
          {connection.status === "reauth_required" ? <Badge tone="warning">Reconnect needed</Badge> : null}
        </div>
        <CardDescription>
          Autonoetic reads only the files you pick in Google&apos;s file picker, never the rest of your Drive, and never
          changes them. Picked files are checked for changes every 15 minutes.
        </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-5 pt-5">
        {connection.status === "reauth_required" ? (
          <Alert variant="warning">
            <AlertTitle>Google access expired</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center gap-3">
              <span>Syncing has stopped. What was read is kept. Reconnect to continue.</span>
              <Button size="sm" onClick={() => reconnect.mutate(connection.id)} disabled={reconnect.isPending}>
                Reconnect
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}

        {connected && !connection.drive_granted ? (
          <div className="flex flex-col gap-3">
            <p className="text-sm">
              Google will ask you to let Autonoetic see the Drive files you choose with it. Nothing is read until you pick a
              file.
            </p>
            <div>
              <Button onClick={() => allow.mutate()} disabled={allow.isPending}>
                {allow.isPending ? "Opening Google…" : "Allow Drive access"}
              </Button>
            </div>
          </div>
        ) : null}

        {connected && connection.drive_granted ? (
          <div className="flex flex-col gap-3">
            <fieldset className="flex flex-col gap-2 text-sm">
              <legend className="mb-1 font-medium">Tag for the files you pick</legend>
              <label className="flex items-start gap-2">
                <input
                  type="radio"
                  name={`${ids}-tag`}
                  className="mt-0.5 size-4 accent-primary"
                  checked={tag === "normal"}
                  onChange={() => setTag("normal")}
                />
                <span>
                  <span className="font-medium">Normal</span> — used like your other documents
                </span>
              </label>
              <label className="flex items-start gap-2">
                <input
                  type="radio"
                  name={`${ids}-tag`}
                  className="mt-0.5 size-4 accent-primary"
                  checked={tag === "authoritative"}
                  onChange={() => setTag("authoritative")}
                />
                <span>
                  <span className="font-medium">Authoritative</span> — the reference when your sources disagree (for
                  example an official handbook or schedule)
                </span>
              </label>
              <p className="text-muted-foreground">To change a file&apos;s tag, pick it again with the tag you want.</p>
            </fieldset>
            {config.data ? (
              <div className="flex flex-col gap-2 rounded-lg border-l-2 border-primary/40 bg-surface-sunken p-3 text-sm">
                <p className="text-muted-foreground">
                  For each file you pick, this consent (v{config.data.consent.version}) is recorded:
                </p>
                <p>{config.data.consent.text}</p>
              </div>
            ) : null}
            {config.isError ? (
              <div className="flex flex-wrap items-center gap-3">
                <p role="alert" className="text-sm text-destructive">
                  The file picker couldn&apos;t be prepared: {describeError(config.error)}
                </p>
                <Button variant="outline" size="sm" onClick={() => void config.refetch()}>
                  Retry
                </Button>
              </div>
            ) : null}
            {pickerUnavailable ? (
              <p className="text-sm text-muted-foreground">The Google file picker isn&apos;t set up on this server yet.</p>
            ) : null}
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={() => pick.mutate()} disabled={!config.data || !!pickerUnavailable || pick.isPending}>
                {pick.isPending ? "Choosing files…" : "Select files from Google Drive"}
              </Button>
              {files.length > 0 ? (
                <Button variant="outline" onClick={() => syncNow.mutate()} disabled={syncNow.isPending}>
                  Sync now
                </Button>
              ) : null}
              {anyStoppable ? (
                <Button variant="outline" onClick={() => open({ title: "Disconnect Google Drive?" })}>
                  Disconnect Drive
                </Button>
              ) : null}
            </div>
          </div>
        ) : null}

        <span role="status" aria-live="polite" className="text-sm text-muted-foreground">
          {pick.isSuccess && pick.data.picked > 0
            ? `Added ${pick.data.picked} file${pick.data.picked === 1 ? "" : "s"}. Reading ${pick.data.picked === 1 ? "it" : "them"} now.`
            : null}
          {pick.isSuccess && pick.data.picked === 0 ? "No files picked." : null}
          {syncNow.isSuccess ? `Checking ${syncNow.data.requested} source${syncNow.data.requested === 1 ? "" : "s"} for changes now.` : null}
          {disconnect.isSuccess ? CHOICES.find((c) => c.value === disconnect.variables.choice)?.done : null}
        </span>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {notConfigured ? "Google Drive isn't set up on this server yet." : describe(error)}
          </p>
        ) : null}

        <section aria-labelledby={`${titleId}-files`} className="flex flex-col gap-2">
          <h3 id={`${titleId}-files`} className="text-sm font-medium">
            Picked files
          </h3>
          {files.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No files picked yet.{connection.drive_granted ? " Use Select files from Google Drive." : ""}
            </p>
          ) : (
            <ul className="flex flex-col divide-y rounded-lg border">
              {files.map((file) => (
                <DriveFileRow
                  key={file.source_id}
                  file={file}
                  onStop={() => open({ title: `Stop collecting “${file.name ?? "this file"}”?`, sourceIds: [file.source_id] })}
                />
              ))}
            </ul>
          )}
        </section>
      </CardContent>

      <AlertDialog open={target !== null} onOpenChange={(next) => (next ? null : setTarget(null))}>
        <AlertDialogContent>
          <AlertDialogTitle>{target?.title}</AlertDialogTitle>
          <AlertDialogDescription>
            {target?.sourceIds
              ? "Autonoetic stops following this file. Choose what happens to what was already read."
              : "Autonoetic stops following every picked file. Choose what happens to what was already read. Google Calendar isn't affected."}
          </AlertDialogDescription>
          <fieldset className="flex flex-col gap-2 text-sm">
            <legend className="sr-only">What happens to what was read</legend>
            {CHOICES.map((c) => (
              <label key={c.value} className="flex items-start gap-2">
                <input
                  type="radio"
                  name={`${ids}-disconnect`}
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
            <p className="text-sm font-medium text-destructive">This can&apos;t be undone. Picking a file again later reads it afresh.</p>
          ) : null}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction destructive={choice !== "stop_collection"} onClick={confirm} disabled={disconnect.isPending}>
              {chosen.action}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}

function DriveFileRow({ file, onStop }: { file: DriveFile; onStop: () => void }) {
  const view = driveFileView(file);
  const type = fileType(file.mime_type);
  return (
    <li className="flex flex-col gap-1 p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{file.name ?? "Drive file (not read yet)"}</span>
        {type ? <span className="text-muted-foreground">{type}</span> : null}
        {file.authority_tag === "authoritative" ? <Badge>Authoritative</Badge> : null}
        <Badge tone={view.tone}>{view.text}</Badge>
        {stoppable(file) ? (
          <Button
            variant="outline"
            size="sm"
            className="ml-auto"
            onClick={onStop}
            aria-label={`Stop collecting ${file.name ?? "this file"}`}
          >
            Stop…
          </Button>
        ) : null}
      </div>
      {view.detail ? <p className={view.tone === "bad" ? "text-destructive" : "text-muted-foreground"}>{view.detail}</p> : null}
      <p className="text-muted-foreground">{syncLine(file)}</p>
      <SyncHealth sourceId={file.source_id} sync={file.sync} />
    </li>
  );
}
