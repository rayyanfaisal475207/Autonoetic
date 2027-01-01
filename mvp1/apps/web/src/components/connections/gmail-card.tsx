"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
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
import { CONNECTIONS_PATH, rememberReturn } from "@/lib/drive";
import {
  type GmailDisconnectChoice,
  type GmailPart,
  gmailCounts,
  gmailView,
  labelName,
  orderLabels,
  reauthNotice,
  RECOMMENDED_LABEL,
} from "@/lib/gmail";
import { navigateTo } from "@/lib/navigation";

const CHOICES: { value: GmailDisconnectChoice; label: string; help: string; done: string }[] = [
  {
    value: "stop_collection",
    label: "Stop collection",
    help: "Stop reading new mail. What was read stays and is still used.",
    done: "Collection stopped. What was read is still used.",
  },
  {
    value: "stop_and_exclude",
    label: "Stop and exclude",
    help: "Stop, keep what was read, but never use it in answers or briefs.",
    done: "Collection stopped. What was read is kept but won't be used.",
  },
  {
    value: "stop_and_delete",
    label: "Stop and delete",
    help: "Stop and delete every message and attachment Autonoetic read, then check that none is left. Your Gmail isn't touched. Its audit log keeps only IDs and hashes of what was deleted, no content.",
    done: "Collection stopped. Deleting what was read.",
  },
];

function when(value: Date): string {
  return new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" }).format(value);
}

export function GmailCard({ connection }: { connection: Connection }) {
  const queryClient = useQueryClient();
  const ids = useId();
  const part = connection.gmail;
  const selectedNow = part.labels.filter((l) => l.selected).map((l) => l.label_id);
  const [labels, setLabels] = useState<string[]>(selectedNow);
  const [attachments, setAttachments] = useState(part.attachments_enabled);
  const [disconnecting, setDisconnecting] = useState(false);
  const [choice, setChoice] = useState<GmailDisconnectChoice>("stop_collection");
  const connected = connection.status === "connected";
  const titleId = `gmail-${connection.id}`;
  const view = gmailView(part);
  const notice = reauthNotice(connection);
  const ordered = orderLabels(part.labels);
  const hasRecommended = part.labels.some((l) => l.recommended);

  const replacePart = (next: GmailPart) =>
    queryClient.setQueryData<Connection[]>(queryKeys.connections, (all) =>
      all?.map((c) => (c.id === connection.id ? { ...c, gmail: next } : c)),
    );

  const reconnect = useGoogleRedirect(CONNECTIONS_PATH);
  const allow = useMutation({
    mutationFn: async () => {
      const out = await unwrap(api().POST("/api/v1/connections/gmail/start", { body: { account_id: connection.id } }));
      rememberReturn(CONNECTIONS_PATH);
      navigateTo(out.authorization_url);
      return out;
    },
  });
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api().PUT("/api/v1/connections/gmail/labels", {
          body: { account_id: connection.id, label_ids: labels, attachments_enabled: attachments },
        }),
      ),
    onSuccess: (out) => replacePart(out),
  });
  const syncNow = useMutation({
    mutationFn: () =>
      unwrap(api().POST("/api/v1/connections/{account_id}/sync", { params: { path: { account_id: connection.id } } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.connections }),
  });
  const disconnect = useMutation({
    mutationFn: (picked: GmailDisconnectChoice) =>
      unwrap(api().POST("/api/v1/connections/gmail/disconnect", { body: { account_id: connection.id, choice: picked } })),
    onSuccess: (out) => {
      replacePart(out);
      setLabels(out.labels.filter((l) => l.selected).map((l) => l.label_id));
      void queryClient.invalidateQueries({ queryKey: queryKeys.sources });
    },
  });

  const removed = selectedNow.filter((id) => !labels.includes(id));
  const dirty =
    [...labels].sort().join() !== [...selectedNow].sort().join() || attachments !== part.attachments_enabled;
  const collecting = part.collecting;
  const notConfigured = allow.error instanceof ApiError && allow.error.code === "service_unavailable";
  const error = allow.error ?? save.error ?? syncNow.error ?? disconnect.error ?? reconnect.error;
  const chosen = CHOICES.find((c) => c.value === choice) ?? CHOICES[0]!;
  const lostGmail = connected && !part.granted && part.sync?.state === "reauth_required";

  return (
    <Card aria-labelledby={titleId}>
      <CardHeader className="flex-row items-start gap-4 border-b bg-surface-sunken/50">
        <SourceTile type="email" className="size-11 rounded-xl [&_svg]:size-5" />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <CardTitle id={titleId}>Gmail · {connection.display_email ?? "account"}</CardTitle>
          {part.source_id !== null || part.granted ? <Badge tone={view.tone}>{view.text}</Badge> : null}
          {connection.status === "reauth_required" ? <Badge tone="warning">Reconnect needed</Badge> : null}
        </div>
        <CardDescription>
          Autonoetic reads only messages with a label you choose, never the rest of your mailbox. It never sends,
          changes or deletes email.
        </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-5 pt-5">
        {notice ? (
          <Alert variant="warning">
            <AlertTitle>Google access ends {when(notice.by)}</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center gap-3">
              <span>
                While Autonoetic is in testing, Google ends access 7 days after you connect. Reconnect before then to keep Gmail,
                Calendar and Drive syncing; nothing is lost either way.
              </span>
              <Button size="sm" onClick={() => reconnect.mutate(connection.id)} disabled={reconnect.isPending}>
                Reconnect now
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}
        {connection.status === "reauth_required" ? (
          <Alert variant="warning">
            <AlertTitle>Google access expired</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center gap-3">
              <span>Gmail syncing has stopped. What was read and your labels are kept. Reconnect to continue.</span>
              <Button size="sm" onClick={() => reconnect.mutate(connection.id)} disabled={reconnect.isPending}>
                Reconnect
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}

        {connected && !part.granted ? (
          <div className="flex flex-col gap-3">
            {lostGmail ? (
              <Alert variant="warning">
                <AlertTitle>Gmail access not renewed</AlertTitle>
                <AlertDescription>You reconnected Google without allowing Gmail. What was read and your labels are kept.</AlertDescription>
              </Alert>
            ) : null}
            <section aria-labelledby={`${titleId}-how`} className="flex flex-col gap-2 rounded-lg border-l-2 border-primary/40 bg-surface-sunken p-3 text-sm">
              <h3 id={`${titleId}-how`} className="font-medium">
                How Gmail works here: labels
              </h3>
              <p>{part.consent.text}</p>
              <ol className="ml-5 list-decimal text-muted-foreground">
                <li>In Gmail, create a label called “{RECOMMENDED_LABEL}” and add it to the emails you want included.</li>
                <li>Connect Gmail below. Google asks you to allow read-only access.</li>
                <li>Choose the labels Autonoetic may read. Nothing is read before you do.</li>
              </ol>
            </section>
            <div>
              <Button onClick={() => allow.mutate()} disabled={allow.isPending}>
                {allow.isPending ? "Opening Google…" : lostGmail ? "Allow Gmail again" : "Connect Gmail"}
              </Button>
            </div>
          </div>
        ) : null}

        {connected && part.granted ? (
          <div className="flex flex-col gap-3">
            <fieldset className="flex flex-col gap-2 text-sm">
              <legend className="mb-1 font-medium">Labels Autonoetic may read</legend>
              {ordered.length === 0 ? <p className="text-muted-foreground">Gmail listed no labels.</p> : null}
              {ordered.map((label) => (
                <label key={label.label_id} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    className="size-4 accent-primary"
                    checked={labels.includes(label.label_id)}
                    onChange={(e) =>
                      setLabels((c) => (e.target.checked ? [...c, label.label_id] : c.filter((id) => id !== label.label_id)))
                    }
                  />
                  <span className="font-medium">{labelName(label)}</span>
                  {label.recommended ? <Badge tone="good">Recommended</Badge> : null}
                  {label.type === "system" ? <span className="text-muted-foreground">(every message in it)</span> : null}
                </label>
              ))}
              {!hasRecommended ? (
                <div className="flex flex-wrap items-center gap-3">
                  <p className="text-muted-foreground">
                    No “{RECOMMENDED_LABEL}” label yet. Create it in Gmail, then refresh the list.
                  </p>
                  <Button variant="outline" size="sm" onClick={() => allow.mutate()} disabled={allow.isPending}>
                    Refresh labels
                  </Button>
                </div>
              ) : null}
            </fieldset>
            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-0.5 size-4 accent-primary"
                checked={attachments}
                onChange={(e) => setAttachments(e.target.checked)}
              />
              <span>
                <span className="font-medium">Also read attachments</span> — PDF, Word (.docx) and text files up to 10
                MB. Off by default; other attachments are never read.
              </span>
            </label>
            {removed.length > 0 && part.source_id !== null ? (
              <p className="text-sm text-warning">
                Autonoetic stops using messages without a chosen label as soon as you save. It deletes them after 30
                days unless you choose their label again.
              </p>
            ) : null}
            {labels.length > 0 ? (
              <div className="flex flex-col gap-2 rounded-lg border-l-2 border-primary/40 bg-surface-sunken p-3 text-sm">
                <p className="text-muted-foreground">When you save, this consent (v{part.consent.version}) is recorded:</p>
                <p>{part.consent.text}</p>
              </div>
            ) : null}
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
                {save.isPending ? "Saving…" : "Save labels"}
              </Button>
              {collecting ? (
                <Button variant="outline" onClick={() => syncNow.mutate()} disabled={syncNow.isPending}>
                  Sync now
                </Button>
              ) : null}
              {part.source_id !== null && part.retained_data === "usable" && collecting ? (
                <Button
                  variant="outline"
                  onClick={() => {
                    setChoice("stop_collection");
                    disconnect.reset();
                    setDisconnecting(true);
                  }}
                >
                  Disconnect Gmail
                </Button>
              ) : null}
            </div>
          </div>
        ) : null}

        <span role="status" aria-live="polite" className="text-sm text-muted-foreground">
          {save.isSuccess ? (save.data.collecting ? "Saved. Reading your labels now." : "Saved. No label is read.") : null}
          {syncNow.isSuccess ? "Checking for new mail now." : null}
          {disconnect.isSuccess ? CHOICES.find((c) => c.value === disconnect.variables)?.done : null}
        </span>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {notConfigured ? "Gmail isn't set up on this server yet." : describeError(error)}
          </p>
        ) : null}

        {part.source_id !== null ? (
          <section aria-labelledby={`${titleId}-status`} className="flex flex-col gap-1 rounded-lg bg-surface-sunken p-3 text-sm">
            <h3 id={`${titleId}-status`} className="font-medium">
              Sync status
            </h3>
            <p className="flex flex-wrap items-center gap-2">
              <Badge tone={view.tone}>{view.text}</Badge>
              <span className="text-muted-foreground">{gmailCounts(part)}</span>
            </p>
            {view.detail ? <p className={view.tone === "bad" ? "text-destructive" : "text-muted-foreground"}>{view.detail}</p> : null}
            <SyncHealth sourceId={part.source_id} sync={part.sync} />
            {part.excluded > 0 ? (
              <p className="text-muted-foreground">
                {part.excluded} message{part.excluded === 1 ? " is" : "s are"} excluded: {part.excluded === 1 ? "its" : "their"}{" "}
                label was removed. Not used now; deleted after 30 days unless labelled again.
              </p>
            ) : null}
            {part.capped ? (
              <p className="text-muted-foreground">
                Only the newest 2,000 messages from the last 90 days were read. Narrow the labels to include older mail.
              </p>
            ) : null}
            {part.attachments_enabled ? <p className="text-muted-foreground">Attachments: on (PDF, DOCX, TXT up to 10 MB).</p> : null}
          </section>
        ) : null}
      </CardContent>

      <AlertDialog open={disconnecting} onOpenChange={setDisconnecting}>
        <AlertDialogContent>
          <AlertDialogTitle>Disconnect Gmail?</AlertDialogTitle>
          <AlertDialogDescription>
            Autonoetic stops reading your labels. Choose what happens to what was already read. Google Calendar and Drive
            aren&apos;t affected.
          </AlertDialogDescription>
          <fieldset className="flex flex-col gap-2 text-sm">
            <legend className="sr-only">What happens to what was read</legend>
            {CHOICES.map((c) => (
              <label key={c.value} className="flex items-start gap-2">
                <input
                  type="radio"
                  name={`${ids}-gmail-disconnect`}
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
            <p className="text-sm font-medium text-destructive">This can&apos;t be undone. Choosing labels again later reads them afresh.</p>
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
