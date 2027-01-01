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
import { contactsCounts, type ContactsDisconnectChoice, type ContactsPart, contactsView } from "@/lib/contacts";
import { CONNECTIONS_PATH, rememberReturn } from "@/lib/drive";
import { navigateTo } from "@/lib/navigation";

const CHOICES: { value: ContactsDisconnectChoice; label: string; help: string; done: string }[] = [
  {
    value: "stop_collection",
    label: "Stop collection",
    help: "Stop reading your contacts. The contacts already read stay and still help recognise people.",
    done: "Collection stopped. The contacts already read are still used.",
  },
  {
    value: "stop_and_exclude",
    label: "Stop and exclude",
    help: "Stop, keep the contacts already read, but never use them in answers, suggestions or plans.",
    done: "Collection stopped. The contacts already read are kept but won't be used.",
  },
  {
    value: "stop_and_delete",
    label: "Stop and delete",
    help: "Stop and delete every contact Autonoetic read, and undo the matches they made, then check that none is left. Your Google Contacts aren't touched. Its audit log keeps only IDs and hashes of what was deleted, no content.",
    done: "Collection stopped. Deleting the contacts Autonoetic read.",
  },
];

export function ContactsCard({ connection }: { connection: Connection }) {
  const queryClient = useQueryClient();
  const ids = useId();
  const part = connection.contacts;
  const [disconnecting, setDisconnecting] = useState(false);
  const [choice, setChoice] = useState<ContactsDisconnectChoice>("stop_collection");
  const connected = connection.status === "connected";
  const titleId = `contacts-${connection.id}`;
  const view = contactsView(part);

  // The contacts source has its own per-purpose permissions (SRS 4.2).
  const sources = useQuery({
    queryKey: queryKeys.sources,
    queryFn: () => unwrap(api().GET("/api/v1/sources")),
    enabled: part.source_id !== null,
  });
  const source = sources.data?.find((s) => s.id === part.source_id);

  const replacePart = (next: ContactsPart) =>
    queryClient.setQueryData<Connection[]>(queryKeys.connections, (all) =>
      all?.map((c) => (c.id === connection.id ? { ...c, contacts: next } : c)),
    );

  const reconnect = useGoogleRedirect(CONNECTIONS_PATH);
  const allow = useMutation({
    mutationFn: async () => {
      const out = await unwrap(api().POST("/api/v1/connections/google_contacts/start", { body: { account_id: connection.id } }));
      rememberReturn(CONNECTIONS_PATH);
      navigateTo(out.authorization_url);
      return out;
    },
  });
  const collect = useMutation({
    mutationFn: (on: boolean) =>
      unwrap(api().PUT("/api/v1/connections/google_contacts", { body: { account_id: connection.id, collect: on } })),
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
    mutationFn: (picked: ContactsDisconnectChoice) =>
      unwrap(api().POST("/api/v1/connections/google_contacts/disconnect", { body: { account_id: connection.id, choice: picked } })),
    onSuccess: (out) => {
      replacePart(out);
      void queryClient.invalidateQueries({ queryKey: queryKeys.sources });
      void queryClient.invalidateQueries({ queryKey: ["people"] }); // contact matches may be undone
    },
  });

  const notConfigured = allow.error instanceof ApiError && allow.error.code === "service_unavailable";
  const error = allow.error ?? collect.error ?? syncNow.error ?? disconnect.error ?? reconnect.error;
  const chosen = CHOICES.find((c) => c.value === choice) ?? CHOICES[0]!;
  const lost = connected && !part.granted && part.sync?.state === "reauth_required";
  const deleting = part.retained_data === "delete_requested" || part.retained_data === "deleted";
  const consent = (
    <section
      aria-labelledby={`${titleId}-how`}
      className="flex flex-col gap-2 rounded-lg border-l-2 border-primary/40 bg-surface-sunken p-3 text-sm"
    >
      <h3 id={`${titleId}-how`} className="font-medium">
        How Google Contacts works here
      </h3>
      <p>{part.consent.text}</p>
      <p className="text-muted-foreground">Consent v{part.consent.version} is recorded when collection starts.</p>
    </section>
  );

  return (
    <Card aria-labelledby={titleId}>
      <CardHeader className="flex-row items-start gap-4 border-b bg-surface-sunken/50">
        <SourceTile type="contacts" className="size-11 rounded-xl [&_svg]:size-5" />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle id={titleId}>Google Contacts · {connection.display_email ?? "account"}</CardTitle>
            {part.collecting ? <Badge tone="good">Collecting</Badge> : null}
            {connection.status === "reauth_required" ? <Badge tone="warning">Reconnect needed</Badge> : null}
          </div>
          <CardDescription>
            Autonoetic reads only your contacts&apos; names, email addresses and organizations, to recognise people. It
            never adds, changes or deletes a contact.
          </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-5 pt-5">
        {connection.status === "reauth_required" ? (
          <Alert variant="warning">
            <AlertTitle>Google access expired</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center gap-3">
              <span>Contacts syncing has stopped. The contacts already read are kept. Reconnect to continue.</span>
              <Button size="sm" onClick={() => reconnect.mutate(connection.id)} disabled={reconnect.isPending}>
                Reconnect
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}

        {connected && !part.granted ? (
          <div className="flex flex-col gap-3">
            {lost ? (
              <Alert variant="warning">
                <AlertTitle>Google Contacts access not renewed</AlertTitle>
                <AlertDescription>You reconnected Google without allowing Contacts. The contacts already read are kept.</AlertDescription>
              </Alert>
            ) : null}
            {consent}
            <ol className="ml-5 list-decimal text-sm text-muted-foreground">
              <li>Connect Google Contacts below. Google asks you to allow read-only access.</li>
              <li>Start collecting. Nothing is read before you do.</li>
            </ol>
            <div>
              <Button onClick={() => allow.mutate()} disabled={allow.isPending}>
                {allow.isPending ? "Opening Google…" : lost ? "Allow Google Contacts again" : "Connect Google Contacts"}
              </Button>
            </div>
          </div>
        ) : null}

        {connected && part.granted ? (
          <div className="flex flex-col gap-3">
            {!part.collecting ? consent : null}
            <div className="flex flex-wrap items-center gap-2">
              {part.collecting ? (
                <>
                  <Button variant="outline" onClick={() => syncNow.mutate()} disabled={syncNow.isPending}>
                    Sync now
                  </Button>
                  <Button variant="outline" onClick={() => collect.mutate(false)} disabled={collect.isPending}>
                    Pause collection
                  </Button>
                </>
              ) : (
                <Button onClick={() => collect.mutate(true)} disabled={collect.isPending || deleting}>
                  {collect.isPending ? "Starting…" : "Collect contacts"}
                </Button>
              )}
              {part.source_id !== null && part.retained_data === "usable" ? (
                <Button
                  variant="outline"
                  onClick={() => {
                    setChoice("stop_collection");
                    disconnect.reset();
                    setDisconnecting(true);
                  }}
                >
                  Disconnect Google Contacts
                </Button>
              ) : null}
            </div>
          </div>
        ) : null}

        <span role="status" aria-live="polite" className="text-sm text-muted-foreground">
          {collect.isSuccess ? (collect.data.collecting ? "Collecting. Reading your contacts now." : "Collection paused.") : null}
          {syncNow.isSuccess ? "Checking for changes now." : null}
          {disconnect.isSuccess ? CHOICES.find((c) => c.value === disconnect.variables)?.done : null}
        </span>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {notConfigured ? "Google Contacts isn't set up on this server yet." : describeError(error)}
          </p>
        ) : null}

        {view ? (
          <section aria-labelledby={`${titleId}-state`} className="flex flex-col gap-2 rounded-lg bg-surface-sunken p-3 text-sm">
            <h3 id={`${titleId}-state`} className="font-medium">
              Your contacts
            </h3>
            <p className="flex flex-wrap items-center gap-2">
              <Badge tone={view.tone}>{view.text}</Badge>
              <span className="text-muted-foreground">{contactsCounts(part)}</span>
            </p>
            {view.detail ? <p className={view.tone === "bad" ? "text-destructive" : "text-muted-foreground"}>{view.detail}</p> : null}
            <SyncHealth sourceId={part.source_id} sync={part.sync} />
            {source ? (
              <details className="rounded-md border bg-card">
                <summary className="cursor-pointer px-3 py-2 font-medium">What your contacts may be used for</summary>
                <div className="overflow-x-auto border-t">
                  <PermissionTable source={source} caption="What your Google Contacts may be used for" />
                </div>
              </details>
            ) : null}
          </section>
        ) : null}
      </CardContent>

      <AlertDialog open={disconnecting} onOpenChange={setDisconnecting}>
        <AlertDialogContent>
          <AlertDialogTitle>Disconnect Google Contacts?</AlertDialogTitle>
          <AlertDialogDescription>
            Autonoetic stops reading your contacts. Choose what happens to the contacts already read. Google Calendar,
            Drive, Gmail and Tasks aren&apos;t affected.
          </AlertDialogDescription>
          <fieldset className="flex flex-col gap-2 text-sm">
            <legend className="sr-only">What happens to the contacts already read</legend>
            {CHOICES.map((c) => (
              <label key={c.value} className="flex items-start gap-2">
                <input
                  type="radio"
                  name={`${ids}-contacts-disconnect`}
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
            <p className="text-sm font-medium text-destructive">This can&apos;t be undone. Collecting again later reads your contacts afresh.</p>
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
