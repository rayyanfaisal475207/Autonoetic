import type { ReactNode } from "react";

import { StateBadge, type MemoryState } from "@/components/memory-ui/state-badge";
import { cn } from "@/lib/utils";

export interface TimeRailItem {
  id: string;
  /** The value at this point in time. */
  value: ReactNode;
  state: MemoryState;
  /** Badge text when the default word is not enough ("Earlier · until 14 Mar"). */
  stateText?: ReactNode;
  /** A badge in place of the state badge, for rails that are not about memory (a milestone's
   * status, wireframe §18c). `state` still draws the node. */
  badge?: ReactNode;
  /** When this value started or was recorded. */
  when?: ReactNode;
  /** Who or what changed it, its citations, its reason. */
  meta?: ReactNode;
  children?: ReactNode;
}

/**
 * Time as a first-class dimension (plan §5.2): a vertical line with dated nodes. The current
 * value is a filled node; earlier ones are hollow and muted, never styled as current.
 */
export function TimeRail({ items, label, className }: { items: TimeRailItem[]; label: string; className?: string }) {
  return (
    <ol aria-label={label} className={cn("relative flex flex-col", className)}>
      {items.map((item, index) => {
        const current = item.state === "current";
        const last = index === items.length - 1;
        return (
          <li key={item.id} className="relative grid grid-cols-[1.5rem_1fr] gap-x-3 pb-5 last:pb-0">
            {!last ? <span aria-hidden className="absolute bottom-0 left-[0.6875rem] top-5 w-px bg-border" /> : null}
            <span aria-hidden className="relative mt-1 flex size-6 items-start justify-center">
              <span
                className={cn(
                  "mt-0.5 block size-3 rounded-full",
                  current
                    ? "bg-primary ring-4 ring-primary-soft"
                    : item.state === "conflict"
                      ? "border-2 border-state-conflict bg-card"
                      : item.state === "possible"
                        ? "border-2 border-dashed border-state-possible bg-card"
                        : "border-2 border-state-earlier/60 bg-card",
                )}
              />
            </span>
            <div className="flex min-w-0 flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className={cn("font-medium", current ? "text-foreground" : "text-muted-foreground")}>{item.value}</span>
                {item.badge ?? <StateBadge state={item.state}>{item.stateText}</StateBadge>}
              </div>
              {item.when ? <span className="text-small text-muted-foreground tabular">{item.when}</span> : null}
              {item.meta ? <div className="text-small text-muted-foreground">{item.meta}</div> : null}
              {item.children}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
