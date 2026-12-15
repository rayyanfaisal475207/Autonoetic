import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * Serif H1, a one-line description, actions on the right (plan §5.1). `eyebrow` sits above the
 * title (the group, or a back link).
 */
export function PageHeader({
  title,
  description,
  actions,
  eyebrow,
  className,
  titleId,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  eyebrow?: ReactNode;
  className?: string;
  titleId?: string;
}) {
  return (
    <header className={cn("flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between", className)}>
      <div className="flex min-w-0 flex-col gap-1.5">
        {eyebrow ? <div className="text-caption font-medium uppercase tracking-[0.08em] text-muted-foreground">{eyebrow}</div> : null}
        <h1 id={titleId} className="text-h1 text-balance">
          {title}
        </h1>
        {description ? <p className="max-w-2xl text-sm text-muted-foreground text-pretty">{description}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}
