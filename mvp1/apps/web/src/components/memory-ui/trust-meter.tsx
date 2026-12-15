import { cn } from "@/lib/utils";

export type TrustLevel = "low" | "medium" | "high";

export function trustLevel(value: number): TrustLevel {
  if (value < 0.4) return "low";
  if (value < 0.7) return "medium";
  return "high";
}

/**
 * Explanation trust from MVP2 10 as three segments plus words (plan §5.2). A measurement only:
 * the text says the level and the percentage, so colour carries nothing on its own.
 */
export function TrustMeter({
  value,
  label = "Explanation trust",
  basis,
  className,
}: {
  value: number;
  label?: string;
  basis?: string;
  className?: string;
}) {
  const level = trustLevel(value);
  const filled = level === "low" ? 1 : level === "medium" ? 2 : 3;
  return (
    <span className={cn("inline-flex items-center gap-2 text-caption text-muted-foreground", className)} title={basis}>
      <span aria-hidden className="inline-flex gap-0.5">
        {[0, 1, 2].map((i) => (
          <span key={i} className={cn("h-1.5 w-3 rounded-full", i < filled ? "bg-primary" : "bg-border")} />
        ))}
      </span>
      <span>
        {label}: {level} ({Math.round(value * 100)}%)
      </span>
    </span>
  );
}
