import { CircleHelp } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * An abstention as a designed outcome, not an error (plan §5.2, wireframes §4): a calm card
 * that says the sources don't say, what is missing, and what would fix it. Never shows chips.
 */
export function AbstainCard({
  title = "Your sources don't say.",
  children,
  missing,
  actions,
  className,
}: {
  title?: ReactNode;
  children?: ReactNode;
  missing?: ReactNode[];
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex gap-3 rounded-lg border border-dashed border-state-possible/40 bg-card p-4", className)}>
      <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-state-possible-soft">
        <CircleHelp aria-hidden className="size-4 text-state-possible" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1.5 text-sm">
        <p className="font-medium text-foreground">{title}</p>
        {children ? <div className="text-muted-foreground">{children}</div> : null}
        {missing && missing.length > 0 ? (
          <div className="text-muted-foreground">
            <span className="font-medium text-foreground">Missing: </span>
            {missing.length === 1 ? (
              missing[0]
            ) : (
              <ul className="ml-4 list-disc">
                {missing.map((m, i) => (
                  <li key={i}>{m}</li>
                ))}
              </ul>
            )}
          </div>
        ) : null}
        {actions ? <div className="mt-1 flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
    </div>
  );
}
