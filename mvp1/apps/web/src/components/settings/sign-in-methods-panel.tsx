"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { describeGoogleError } from "@/components/auth/google-sign-in-button";
import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api, queryKeys, unwrap } from "@/lib/api";
import { navigateTo } from "@/lib/navigation";

function when(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value));
}

function passwordMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 401) return "That password is wrong.";
  return describeGoogleError(error);
}

/** Link Google from settings: the password proves it's you, then Google confirms the account. */
function LinkGoogle() {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const start = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/auth/google/link/start", { body: { password } })),
    onSuccess: (data) => navigateTo(data.authorization_url),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (password) start.mutate();
  }

  if (!open) {
    return (
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
        Link Google account
      </Button>
    );
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
      <div className="flex flex-col gap-2">
        <Label htmlFor="link-google-password">Your Autonoetic password</Label>
        <Input
          id="link-google-password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </div>
      {start.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {passwordMessage(start.error)}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={!password || start.isPending || start.isSuccess}>
          {start.isPending || start.isSuccess ? "Opening Google…" : "Continue to Google"}
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function UnlinkGoogle({ identityId, email }: { identityId: string; email: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const unlink = useMutation({
    mutationFn: () =>
      unwrap(
        api().POST("/api/v1/auth/google/identities/{identity_id}/unlink", {
          params: { path: { identity_id: identityId } },
          body: { password },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.signInMethods }),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (password) unlink.mutate();
  }

  if (!open) {
    return (
      <Button variant="outline" size="sm" onClick={() => setOpen(true)} aria-label={`Unlink ${email}`}>
        Unlink
      </Button>
    );
  }
  return (
    <form onSubmit={submit} className="flex w-full flex-col gap-3" noValidate>
      <div className="flex flex-col gap-2">
        <Label htmlFor="unlink-google-password">Your Autonoetic password</Label>
        <Input
          id="unlink-google-password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </div>
      {unlink.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {passwordMessage(unlink.error)}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="destructive" size="sm" disabled={!password || unlink.isPending}>
          {unlink.isPending ? "Unlinking…" : "Unlink Google"}
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** How you can sign in: your password, and the Google account linked to it (AU1). */
export function SignInMethodsPanel() {
  const methods = useQuery({
    queryKey: queryKeys.signInMethods,
    queryFn: () => unwrap(api().GET("/api/v1/auth/sign-in-methods")),
  });

  if (methods.isPending) return <Pending label="Loading sign-in methods" />;
  if (methods.isError) return <PanelError error={methods.error} onRetry={() => void methods.refetch()} />;
  const { password_set: passwordSet, google } = methods.data;
  const linked = google[0];

  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col divide-y rounded-md border">
        <li className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
          <p className="font-medium">Email and password</p>
          {passwordSet ? <Badge tone="good">Set</Badge> : <Badge>Not set</Badge>}
        </li>
        <li className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
          <div>
            <p className="flex items-center gap-2 font-medium">
              Google
              {linked ? <Badge tone="good">Linked</Badge> : null}
            </p>
            <p className="text-muted-foreground">
              {linked
                ? `${linked.email} · linked ${when(linked.linked_at)}${
                    linked.last_sign_in_at ? ` · last used ${when(linked.last_sign_in_at)}` : ""
                  }`
                : "Not linked."}
            </p>
          </div>
          {linked ? (
            passwordSet ? (
              <UnlinkGoogle identityId={linked.id} email={linked.email} />
            ) : (
              <p className="text-sm text-muted-foreground">Google is your only way to sign in.</p>
            )
          ) : passwordSet ? (
            <LinkGoogle />
          ) : null}
        </li>
      </ul>
      <p className="text-sm text-muted-foreground">
        Signing in with Google shares only your name and email address. It doesn&apos;t connect your
        Calendar, Drive or Gmail: connect those from Sources, each with its own consent.
      </p>
    </div>
  );
}
