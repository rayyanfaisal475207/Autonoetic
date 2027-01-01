"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useId, useRef, useState, type FormEvent } from "react";

import { describeGoogleError } from "@/components/auth/google-sign-in-button";
import { safeNext } from "@/components/auth/sign-in-form";
import { Pending } from "@/components/panel-state";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api, describeError, queryKeys, unwrap, type GoogleSignInResult } from "@/lib/api";
import { TERMS_CHANGED, termsKey, useProductTerms } from "@/lib/terms";

function detectedTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

function callbackMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 400) return "This sign-in attempt expired or was started in another browser. Start again.";
    if (error.status === 401) return "Google couldn't confirm your account. Try again.";
    if (error.status === 409) return error.problem.detail ?? "That Google account is already linked.";
  }
  return describeGoogleError(error);
}

function Failed({ message }: { message: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Google sign-in didn&apos;t finish</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <Alert variant="destructive">
          <AlertDescription>{message}</AlertDescription>
        </Alert>
        <p className="text-sm">
          <Link className={buttonVariants({ variant: "default" })} href="/sign-in">
            Back to sign in
          </Link>
        </p>
      </CardContent>
    </Card>
  );
}

/** A new person: the same product terms as email sign-up, then the account is created. */
function GoogleSignup({ email, suggestedName }: { email: string; suggestedName: string | null }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const termsId = useId();
  const [displayName, setDisplayName] = useState(suggestedName ?? "");
  const [accepted, setAccepted] = useState(false);
  const { data: terms, error: termsError } = useProductTerms();
  const signup = useMutation({
    mutationFn: () =>
      unwrap(
        api().POST("/api/v1/auth/google/signup", {
          body: {
            display_name: displayName,
            timezone: detectedTimeZone(),
            accept_product_consent: true,
            // The version shown below; the server records its own current text (REQ-4.1-01).
            product_consent_version: terms?.version,
          },
        }),
      ),
    onError: (failure) => {
      if (failure instanceof ApiError && failure.status === 412) {
        setAccepted(false);
        void queryClient.invalidateQueries({ queryKey: termsKey });
      }
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.me });
      router.replace("/");
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (accepted && displayName && terms) signup.mutate();
  }

  const error = signup.error;
  let message: string | null = null;
  if (error instanceof ApiError && error.code === "conflict") {
    message = "An account with this email already exists. Sign in with its password instead.";
  } else if (error instanceof ApiError && error.status === 412) message = TERMS_CHANGED;
  else if (error) message = callbackMessage(error);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Create your account</CardTitle>
        <CardDescription>
          Signed in with Google as <strong className="text-foreground">{email}</strong>. A synthetic
          test account: real personal data is blocked here.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
          {message ? (
            <Alert variant="destructive">
              <AlertDescription>{message}</AlertDescription>
            </Alert>
          ) : null}
          <div className="flex flex-col gap-2">
            <Label htmlFor="google-display-name">Display name</Label>
            <Input
              id="google-display-name"
              autoComplete="nickname"
              required
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <p id={termsId} className="text-sm font-medium">
              {terms ? `Product terms v${terms.version}` : "Product terms"}
            </p>
            <div
              tabIndex={0}
              role="region"
              aria-labelledby={termsId}
              className="max-h-40 overflow-y-auto whitespace-pre-line rounded-md border p-3 text-sm text-muted-foreground"
            >
              {terms?.text ?? (termsError ? describeError(termsError) : "Loading the terms…")}
            </div>
            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-0.5 size-4 accent-primary"
                checked={accepted}
                onChange={(e) => setAccepted(e.target.checked)}
              />
              <span>I accept the product terms (required)</span>
            </label>
          </div>
          <p className="text-sm text-muted-foreground">
            Google shares only your name and email address. Your Calendar, Drive and Gmail stay
            unconnected until you connect them from Sources.
          </p>
          <Button type="submit" disabled={signup.isPending || !terms || !accepted || !displayName}>
            {signup.isPending ? "Creating account…" : "Create account"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

/** The Google email already has an account: its password links Google (once) and signs in. */
function GoogleLink({ email }: { email: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [password, setPassword] = useState("");
  const link = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/auth/google/link", { body: { password } })),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.me });
      router.replace("/");
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (password) link.mutate();
  }

  const error = link.error;
  let message: string | null = null;
  if (error instanceof ApiError && error.status === 401) message = "That password is wrong.";
  else if (error) message = callbackMessage(error);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Link your Google account</CardTitle>
        <CardDescription>
          An Autonoetic account already uses <strong className="text-foreground">{email}</strong>.
          Enter its password to link Google. You only need to do this once.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
          {message ? (
            <Alert variant="destructive">
              <AlertDescription>{message}</AlertDescription>
            </Alert>
          ) : null}
          <div className="flex flex-col gap-2">
            <Label htmlFor="google-link-password">Password</Label>
            <Input
              id="google-link-password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <Button type="submit" disabled={link.isPending || !password}>
            {link.isPending ? "Linking…" : "Link and sign in"}
          </Button>
          <p className="text-center text-sm text-muted-foreground">
            <Link className="font-medium text-foreground underline underline-offset-4" href="/sign-in">
              Cancel
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  );
}

function GoogleCallbackSteps() {
  const router = useRouter();
  const params = useSearchParams();
  const queryClient = useQueryClient();
  const code = params.get("code");
  const state = params.get("state");
  const denied = params.get("error");
  const sent = useRef(false);
  const complete = useMutation({
    mutationFn: (body: { code: string; state: string }) =>
      unwrap(api().POST("/api/v1/auth/google", { body })),
    onSuccess: async (result: GoogleSignInResult) => {
      if (result.outcome === "signed_in" || result.outcome === "linked") {
        await queryClient.invalidateQueries({ queryKey: queryKeys.me });
        await queryClient.invalidateQueries({ queryKey: queryKeys.signInMethods });
        router.replace(safeNext(result.next ?? null));
      }
    },
  });
  const { mutate } = complete;

  useEffect(() => {
    // The code is single use: post it once, also under React's development double effects.
    if (sent.current || denied || !code || !state) return;
    sent.current = true;
    mutate({ code, state });
  }, [code, state, denied, mutate]);

  if (denied) {
    return (
      <Failed
        message={
          denied === "access_denied"
            ? "You cancelled signing in with Google."
            : "Google didn't sign you in. Try again."
        }
      />
    );
  }
  if (!code || !state) return <Failed message="This page needs a response from Google. Start again from the sign-in page." />;
  if (complete.isError) return <Failed message={callbackMessage(complete.error)} />;
  const result = complete.data;
  if (result?.outcome === "signup_required") {
    return <GoogleSignup email={result.email ?? ""} suggestedName={result.display_name ?? null} />;
  }
  if (result?.outcome === "link_required") return <GoogleLink email={result.email ?? ""} />;
  return (
    <Card>
      <CardContent className="flex flex-col items-center gap-1 pt-5 text-center">
        <Pending label="Signing you in" />
      </CardContent>
    </Card>
  );
}

/** `/auth/google/callback`: where Google sends the browser back after sign-in. */
export function GoogleCallback() {
  return (
    <Suspense>
      <GoogleCallbackSteps />
    </Suspense>
  );
}
