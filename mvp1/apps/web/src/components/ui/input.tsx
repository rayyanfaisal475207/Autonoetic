import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

export const fieldClasses =
  "w-full rounded-md border border-input bg-card px-3 text-sm text-foreground shadow-xs transition-[border-color,box-shadow] duration-150 ease-soft placeholder:text-muted-foreground hover:border-primary/40 focus-visible:border-ring focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring/40 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn("flex h-10 py-2", fieldClasses, className)} {...props} />;
}
