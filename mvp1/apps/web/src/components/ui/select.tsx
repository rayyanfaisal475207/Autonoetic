import { ChevronDown } from "lucide-react";
import type { ComponentProps } from "react";

import { fieldClasses } from "@/components/ui/input";
import { cn } from "@/lib/utils";

/**
 * A native select in the design's style. Native on purpose: it keeps the platform's keyboard
 * and screen-reader behaviour, and the label and value semantics the tests rely on.
 */
export function Select({ className, wrapperClassName, ...props }: ComponentProps<"select"> & { wrapperClassName?: string }) {
  return (
    <span className={cn("relative inline-flex w-full", wrapperClassName)}>
      <select className={cn("h-10 appearance-none pr-9", fieldClasses, className)} {...props} />
      <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
    </span>
  );
}
