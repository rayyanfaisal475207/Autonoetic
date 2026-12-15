import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 whitespace-nowrap rounded-sm border px-1.5 py-0.5 text-caption font-medium [&_svg]:size-3.5 [&_svg]:shrink-0",
  {
    variants: {
      tone: {
        neutral: "border-border bg-card text-muted-foreground",
        primary: "border-transparent bg-primary-soft text-primary-soft-foreground",
        evidence: "border-transparent bg-evidence-soft text-evidence",
        good: "border-transparent bg-state-current-soft text-state-current",
        warning: "border-transparent bg-state-possible-soft text-state-possible",
        bad: "border-transparent bg-state-conflict-soft text-state-conflict",
        earlier: "border-transparent bg-state-earlier-soft text-state-earlier",
        excluded: "border-transparent bg-state-excluded-soft text-state-excluded",
      },
      shape: {
        default: "",
        pill: "rounded-full px-2",
      },
    },
    defaultVariants: { tone: "neutral", shape: "default" },
  },
);

export function Badge({
  className,
  tone,
  shape,
  ...props
}: ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone, shape }), className)} {...props} />;
}

export { badgeVariants };
