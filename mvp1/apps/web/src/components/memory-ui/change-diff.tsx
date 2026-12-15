import { ArrowRight, History } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * `earlier → current` (plan §5.2). The earlier value is muted with a History icon, never struck
 * through and never styled as current; screen readers hear "Earlier … now …".
 */
export function ChangeDiff({
  earlier,
  current,
  earlierCitation,
  currentCitation,
  className,
}: {
  earlier: ReactNode;
  current: ReactNode;
  earlierCitation?: ReactNode;
  currentCitation?: ReactNode;
  className?: string;
}) {
  return (
    <span className={cn("inline-flex flex-wrap items-center gap-x-2 gap-y-1", className)}>
      <span className="inline-flex items-center gap-1 rounded-sm bg-state-earlier-soft px-1.5 py-0.5 text-state-earlier">
        <History aria-hidden className="size-3.5" />
        <span className="sr-only">Earlier: </span>
        {earlier}
        {earlierCitation}
      </span>
      <ArrowRight aria-hidden className="size-3.5 text-muted-foreground" />
      <span className="inline-flex items-center gap-1 font-medium text-foreground">
        <span className="sr-only">now </span>
        {current}
        {currentCitation}
      </span>
    </span>
  );
}
