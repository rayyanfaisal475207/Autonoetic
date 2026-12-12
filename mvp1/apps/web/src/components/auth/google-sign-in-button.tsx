"use client";

import { useMutation } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { ApiError, api, describeError, unwrap } from "@/lib/api";
import { navigateTo } from "@/lib/navigation";

/** Shown under a failed "Continue with Google" or Google callback. */
export function describeGoogleError(error: unknown): string {
  if (error instanceof ApiError && error.code === "service_unavailable") {
    return "Google sign-in isn't available right now. Use your email and password, or try again later.";
  }
  return describeError(error);
}

/**
 * "Continue with Google" (AU1). Asks the API for Google's sign-in page, then leaves for it.
 * Signing in with Google asks only for your name and email address: it never connects your
 * Calendar, Drive or Gmail (those are connected from Sources, each with its own consent).
 */
export function GoogleSignInButton({ next }: { next?: string | null }) {
  const start = useMutation({
    mutationFn: () =>
      unwrap(api().POST("/api/v1/auth/google/start", { body: { next: next ?? null } })),
    onSuccess: (data) => navigateTo(data.authorization_url),
  });
  const leaving = start.isPending || start.isSuccess;

  return (
    <div className="flex flex-col gap-2">
      <Button type="button" variant="outline" onClick={() => start.mutate()} disabled={leaving}>
        {leaving ? "Opening Google…" : "Continue with Google"}
      </Button>
      {start.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {describeGoogleError(start.error)}
        </p>
      ) : null}
    </div>
  );
}

/** The "or" between Google and the email form. */
export function OrDivider() {
  return (
    <div className="flex items-center gap-3 text-sm text-muted-foreground">
      <span aria-hidden="true" className="h-px flex-1 bg-border" />
      <span>or</span>
      <span aria-hidden="true" className="h-px flex-1 bg-border" />
    </div>
  );
}
