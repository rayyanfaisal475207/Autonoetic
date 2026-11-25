"use client";

import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { describeError } from "@/lib/api";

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
    <div role="status" aria-live="polite" className="flex items-center gap-2 p-6 text-sm text-muted-foreground">
      <Loader2 aria-hidden className="size-4 animate-spin" />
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
  return (
    <Alert variant="destructive" className="m-6 w-auto">
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="flex flex-wrap items-center gap-3">
        <span>{describeError(error)}</span>
        {onRetry ? (
          <Button variant="outline" size="sm" onClick={onRetry}>
            Retry
          </Button>
        ) : null}
      </AlertDescription>
    </Alert>
  );
}
