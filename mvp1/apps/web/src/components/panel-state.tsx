"use client";

import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { ErrorState } from "@/components/ui/states";
import { describeError, isConsentRequired } from "@/lib/api";

export const SLOW_AFTER_MS = 10_000;

/**
 * Loading state with a status message. C01: no silent spinner longer than 10 s, so after
 * ``slowAfterMs`` the panel says what is still happening.
 */
export function Pending({
  label = "Loading",
  slowMessage = "Still working. This is taking longer than usual.",
  slowAfterMs = SLOW_AFTER_MS,
}: {
  label?: string;
  slowMessage?: string;
  slowAfterMs?: number;
}) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), slowAfterMs);
    return () => window.clearTimeout(timer);
  }, [slowAfterMs]);
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-2.5 px-1 py-6 text-sm text-muted-foreground">
      <Loader2 aria-hidden className="size-4 animate-spin text-primary" />
      <span>{slow ? slowMessage : `${label}…`}</span>
    </div>
  );
}

/** C01: a visible error state per panel, with retry. */
export function PanelError({
  error,
  onRetry,
  title = "This panel couldn't load",
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
}) {
  if (isConsentRequired(error)) {
    // Not a failure: the user withdrew the product terms, or the terms changed since they
    // accepted them. The banner says which and explains how to return.
    return (
      <Alert variant="warning" className="my-4 w-auto">
        <AlertTitle>Not available until you accept the product terms</AlertTitle>
        <AlertDescription>
          Your data isn&apos;t used until you accept the current terms.{" "}
          <Link href="/settings#consents" className="font-medium text-foreground underline underline-offset-4">
            Review the terms
          </Link>
          , or{" "}
          <Link href="/settings#data" className="font-medium text-foreground underline underline-offset-4">
            delete documents, sources or single items
          </Link>
          .
        </AlertDescription>
      </Alert>
    );
  }
  return <ErrorState className="my-4" title={title} description={describeError(error)} onRetry={onRetry} />;
}
