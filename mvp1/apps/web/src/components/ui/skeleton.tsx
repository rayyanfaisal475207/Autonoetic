import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/** A placeholder shaped like the content it replaces; shimmers slowly unless motion is reduced. */
export function Skeleton({ className, ...props }: ComponentProps<"div">) {
  return <div aria-hidden className={cn("skeleton-shimmer animate-shimmer rounded-md", className)} {...props} />;
}
