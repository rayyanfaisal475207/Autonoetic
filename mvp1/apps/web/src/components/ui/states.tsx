import { CircleAlert, WifiOff } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Illustration, type IllustrationKind } from "@/components/ui/illustration";
import { cn } from "@/lib/utils";

/** Illustration, title, one sentence, one action (plan §5.1, wireframes rule 2). */
export function EmptyState({
  title,
  description,
  action,
  illustration = "generic",
  className,
  compact = false,
}: {
  title?: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  illustration?: IllustrationKind;
  className?: string;
  compact?: boolean;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed bg-card/60 text-center",
        compact ? "px-4 py-6" : "px-6 py-10",
        className,
      )}
    >
      {compact ? null : <Illustration kind={illustration} className="mb-2" />}
      {title ? <p className="text-h3 font-semibold">{title}</p> : null}
      {description ? <div className="max-w-md text-sm text-muted-foreground text-pretty">{description}</div> : null}
      {action ? <div className="mt-2 flex flex-wrap items-center justify-center gap-2">{action}</div> : null}
    </div>
  );
}

/** An error, always with Retry when it can be retried. role="alert", so it is announced. */
export function ErrorState({
  title,
  description,
  onRetry,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={cn(
        "flex items-start gap-3 rounded-lg border border-state-conflict/25 bg-state-conflict-soft px-4 py-3 text-sm",
        className,
      )}
    >
      <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-state-conflict" />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <p className="font-semibold text-state-conflict">{title}</p>
        <div className="flex flex-wrap items-center gap-3 text-foreground">
          {description ? <span>{description}</span> : null}
          {onRetry ? (
            <Button variant="outline" size="sm" onClick={onRetry}>
              Retry
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function OfflineState({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2 text-sm text-muted-foreground", className)}>
      <WifiOff aria-hidden className="size-4" />
      You&apos;re offline. This will load when the connection is back.
    </div>
  );
}
