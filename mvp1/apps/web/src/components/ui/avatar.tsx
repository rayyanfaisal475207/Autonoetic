import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/** Two initials from a name: "Dr. Ayesha Malik" → "AM", "sara@x.com" → "S". */
export function initials(name: string): string {
  const words = name
    .replace(/@.*$/, "")
    .replace(/^(dr|mr|mrs|ms|prof)\.?\s+/i, "")
    .split(/[\s._-]+/)
    .filter((w) => /[\p{L}\p{N}]/u.test(w));
  if (words.length === 0) return "?";
  const first = words[0]!.match(/[\p{L}\p{N}]/u)?.[0] ?? "";
  const last = words.length > 1 ? (words[words.length - 1]!.match(/[\p{L}\p{N}]/u)?.[0] ?? "") : "";
  return (first + last).toUpperCase();
}

/** A hue derived from the name, the same every time (plan §5.1). */
export function nameHue(name: string): number {
  let hash = 0;
  for (const char of name) hash = (hash * 31 + char.codePointAt(0)!) >>> 0;
  return hash % 360;
}

/** Initials on a soft tint of the name's hue. Decorative: the name is always written next to it. */
export function Avatar({
  name,
  size = "md",
  className,
  ...props
}: ComponentProps<"span"> & { name: string; size?: "sm" | "md" | "lg" }) {
  const hue = nameHue(name);
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex shrink-0 select-none items-center justify-center rounded-full font-semibold tracking-tight",
        "bg-[oklch(0.93_0.04_var(--avatar-hue))] text-[oklch(0.4_0.1_var(--avatar-hue))] dark:bg-[oklch(0.33_0.06_var(--avatar-hue))] dark:text-[oklch(0.9_0.06_var(--avatar-hue))]",
        size === "sm" && "size-6 text-[0.625rem]",
        size === "md" && "size-8 text-xs",
        size === "lg" && "size-14 text-lg",
        className,
      )}
      style={{ ["--avatar-hue" as string]: hue }}
      {...props}
    >
      {initials(name)}
    </span>
  );
}
