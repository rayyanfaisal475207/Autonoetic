"use client";

import { useMutation } from "@tanstack/react-query";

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
      <button type="button" onClick={() => start.mutate()} disabled={leaving} className={GOOGLE_BUTTON}>
        <GoogleG />
        <span>{leaving ? "Opening Google…" : "Continue with Google"}</span>
      </button>
      {start.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {describeGoogleError(start.error)}
        </p>
      ) : null}
    </div>
  );
}

/**
 * Google's own sign-in button look (Google Identity branding: light theme #FFFFFF / #747775 /
 * #1F1F1F, dark theme #131314 / #8E918F / #E3E3E3, the standard "G" mark, Roboto where
 * installed). Not restyled with the app's tokens on purpose.
 */
const GOOGLE_BUTTON =
  "relative inline-flex h-10 w-full items-center justify-center gap-3 rounded-[4px] border border-[#747775] bg-white px-3 font-[Roboto,Arial,sans-serif] text-sm font-medium text-[#1f1f1f] transition-colors hover:bg-[#f2f2f2] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-60 dark:border-[#8e918f] dark:bg-[#131314] dark:text-[#e3e3e3] dark:hover:bg-[#1f1f20]";

/** The standard multi-colour Google "G". */
function GoogleG() {
  return (
    <svg aria-hidden viewBox="0 0 48 48" className="size-[18px] shrink-0">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}

/** The "or" between Google and the email form. */
export function OrDivider() {
  return (
    <div className="flex items-center gap-3 text-caption uppercase tracking-[0.08em] text-muted-foreground">
      <span aria-hidden="true" className="h-px flex-1 bg-border" />
      <span>or</span>
      <span aria-hidden="true" className="h-px flex-1 bg-border" />
    </div>
  );
}
