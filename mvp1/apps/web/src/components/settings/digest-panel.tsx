"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError, api, type Digest, queryKeys, unwrap } from "@/lib/api";

function when(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

function saveMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 412) {
    return "The digest can't be turned on yet. Check the notes above.";
  }
  return "Couldn't save. Try again.";
}

function DigestForm({ digest }: { digest: Digest }) {
  const queryClient = useQueryClient();
  const [enabled, setEnabled] = useState(digest.enabled);
  const save = useMutation({
    mutationFn: () => unwrap(api().PUT("/api/v1/digest", { body: { enabled } })),
    onSuccess: (data) => queryClient.setQueryData(queryKeys.digest, data),
  });
  // Turning it off is always allowed; turning it on needs the relay and a verified address.
  const canEnable = digest.available && digest.address_verified;
  const locked = !digest.enabled && !canEnable;

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
      {!digest.available ? (
        <Alert variant="warning">
          <AlertDescription>Email isn&apos;t set up on this server.</AlertDescription>
        </Alert>
      ) : !digest.address_verified ? (
        <Alert variant="warning">
          <AlertDescription>
            The digest goes only to a verified address. Link a Google account that uses {digest.address} in{" "}
            <a href="#sign-in-methods" className="underline underline-offset-2">
              Sign-in methods
            </a>{" "}
            to verify it.
          </AlertDescription>
        </Alert>
      ) : null}
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          className="size-4 accent-primary"
          checked={enabled}
          disabled={locked}
          aria-describedby="digest-help"
          onChange={(e) => setEnabled(e.target.checked)}
        />
        Send me an email digest
      </label>
      <div id="digest-help" className="flex flex-col gap-1 text-sm text-muted-foreground">
        <p>Related items are grouped into one email, once a day, with titles only.</p>
        <p>
          Sent only to you, at <span className="text-foreground">{digest.address}</span>. Autonoetic never emails anyone
          else.
        </p>
        {digest.last_sent_at ? <p>Last sent {when(digest.last_sent_at)}.</p> : null}
      </div>
      {save.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {saveMessage(save.error)}
        </p>
      ) : save.isSuccess && enabled === digest.enabled ? (
        <p role="status" className="text-sm text-muted-foreground">
          Saved.
        </p>
      ) : null}
      <div className="flex justify-end">
        <Button type="submit" size="sm" disabled={enabled === digest.enabled || save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </Button>
      </div>
    </form>
  );
}

/** The optional email digest (MVP3 M3-14; REQ-4.16-09, SAFE-06): off until turned on, and
 * only ever to the account holder's own verified address. */
export function DigestPanel() {
  const digest = useQuery({
    queryKey: queryKeys.digest,
    queryFn: () => unwrap(api().GET("/api/v1/digest")),
    retry: false,
  });
  if (digest.isPending) return <Pending label="Loading the digest setting" />;
  if (digest.isError) return <PanelError error={digest.error} onRetry={() => void digest.refetch()} />;
  return <DigestForm digest={digest.data} />;
}
