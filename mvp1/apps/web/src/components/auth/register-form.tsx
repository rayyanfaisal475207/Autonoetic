"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState, type FormEvent } from "react";

import { GoogleSignInButton, OrDivider } from "@/components/auth/google-sign-in-button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api, describeError, queryKeys, unwrap } from "@/lib/api";
import { PRODUCT_TERMS } from "@/lib/terms";

function detectedTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export function RegisterForm() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const termsId = useId();
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [accepted, setAccepted] = useState(false);

  const register = useMutation({
    mutationFn: async () => {
      await unwrap(
        api().POST("/api/v1/auth/register", {
          body: {
            email,
            password,
            display_name: displayName,
            timezone: detectedTimeZone(),
            accept_product_consent: true,
            // The exact text shown above; the API stores its hash as the consent record.
            product_consent_version: PRODUCT_TERMS.version,
            product_consent_text: PRODUCT_TERMS.text,
          },
        }),
      );
      await unwrap(api().POST("/api/v1/auth/login", { body: { email, password } }));
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.me });
      router.replace("/");
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (accepted) register.mutate();
  }

  const error = register.error;
  const passwordProblem =
    error instanceof ApiError && error.code === "validation_failed" ? describeError(error) : null;
  const conflict = error instanceof ApiError && error.code === "conflict";
  let message: string | null = null;
  if (conflict) message = "An account with this email already exists.";
  else if (error && !passwordProblem) message = describeError(error);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Create your account</CardTitle>
        <CardDescription>A synthetic test account. Real personal data is blocked here.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <GoogleSignInButton />
        <OrDivider />
        <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
          {message ? (
            <Alert variant="destructive">
              <AlertDescription>
                {message}{" "}
                {conflict ? (
                  <Link className="underline underline-offset-4" href="/sign-in">
                    Sign in
                  </Link>
                ) : null}
              </AlertDescription>
            </Alert>
          ) : null}
          <div className="flex flex-col gap-2">
            <Label htmlFor="display-name">Display name</Label>
            <Input
              id="display-name"
              autoComplete="nickname"
              required
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="register-email">Email</Label>
            <Input
              id="register-email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="register-password">Password</Label>
            <Input
              id="register-password"
              type="password"
              autoComplete="new-password"
              required
              aria-invalid={passwordProblem ? true : undefined}
              aria-describedby="password-help"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <p
              id="password-help"
              className={passwordProblem ? "text-sm text-destructive" : "text-sm text-muted-foreground"}
            >
              {passwordProblem ?? "At least 12 characters. Common or breached passwords are refused."}
            </p>
          </div>
          <div className="flex flex-col gap-2">
            <p id={termsId} className="text-sm font-medium">
              Product terms v{PRODUCT_TERMS.version}
            </p>
            <div
              tabIndex={0}
              role="region"
              aria-labelledby={termsId}
              className="max-h-40 overflow-y-auto whitespace-pre-line rounded-md border p-3 text-sm text-muted-foreground"
            >
              {PRODUCT_TERMS.text}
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
          <Button
            type="submit"
            disabled={register.isPending || !accepted || !displayName || !email || !password}
          >
            {register.isPending ? "Creating account…" : "Create account"}
          </Button>
          <p className="text-center text-sm text-muted-foreground">
            Already registered?{" "}
            <Link className="font-medium text-foreground underline underline-offset-4" href="/sign-in">
              Sign in
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  );
}
