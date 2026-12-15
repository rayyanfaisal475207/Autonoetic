import { CircleCheck, CircleHelp, GitCompareArrows, History, Lock, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/** The fixed memory-state vocabulary (plan §4.1): always an icon and a word, never colour alone. */
export type MemoryState = "current" | "earlier" | "possible" | "conflict" | "excluded" | "former";

export const STATE_META: Record<MemoryState, { icon: LucideIcon; text: string; classes: string }> = {
  current: { icon: CircleCheck, text: "Current", classes: "bg-state-current-soft text-state-current" },
  earlier: { icon: History, text: "Earlier", classes: "bg-state-earlier-soft text-state-earlier" },
  possible: { icon: CircleHelp, text: "Possible", classes: "bg-state-possible-soft text-state-possible" },
  conflict: { icon: GitCompareArrows, text: "Sources disagree", classes: "bg-state-conflict-soft text-state-conflict" },
  excluded: { icon: Lock, text: "Not used", classes: "bg-state-excluded-soft text-state-excluded" },
  former: { icon: History, text: "Former", classes: "bg-state-earlier-soft text-state-earlier" },
};

/**
 * One component, so the vocabulary never drifts. `children` replaces the default word where
 * the state needs more ("Earlier · until 14 Mar", "Owner unclear", "Not used: not selected").
 */
export function StateBadge({ state, children, className }: { state: MemoryState; children?: ReactNode; className?: string }) {
  const meta = STATE_META[state];
  const Icon = meta.icon;
  return (
    <span
      data-state={state}
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap rounded-sm px-1.5 py-0.5 text-caption font-medium",
        meta.classes,
        className,
      )}
    >
      <Icon aria-hidden strokeWidth={2} className="size-3.5 shrink-0" />
      {children ?? meta.text}
    </span>
  );
}
