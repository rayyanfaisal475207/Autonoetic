import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/** A metric: label, value, and its target or change, said in words (plan §5.1). */
export function StatTile({
  label,
  value,
  detail,
  tone = "neutral",
  className,
  children,
}: {
  label: ReactNode;
  value: ReactNode;
  detail?: ReactNode;
  tone?: "neutral" | "good" | "bad";
  className?: string;
  children?: ReactNode;
}) {
  return (
    <div className={cn("flex flex-col gap-1 rounded-lg border bg-card p-4 shadow-xs", className)}>
      <span className="text-caption font-medium text-muted-foreground">{label}</span>
      <span
        className={cn(
          "font-serif text-[1.75rem] font-semibold leading-tight tabular",
          tone === "good" && "text-state-current",
          tone === "bad" && "text-state-conflict",
        )}
      >
        {value}
      </span>
      {detail ? <span className="text-small text-muted-foreground">{detail}</span> : null}
      {children}
    </div>
  );
}
