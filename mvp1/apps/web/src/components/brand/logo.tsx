import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/**
 * The mark: a point (the self) inside an open orbit (time), with a small dot on the arc (a
 * remembered moment). Drawn in currentColor so it works on any background and in both themes.
 */
export function LogoMark({ className, title, ...props }: ComponentProps<"svg"> & { title?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      className={cn("size-6 shrink-0", className)}
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true}
      {...props}
    >
      {title ? <title>{title}</title> : null}
      {/* ~300° arc, gap at the upper right */}
      <path
        d="M19.11 4.41 A12 12 0 1 0 27.59 12.89"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      <circle cx="16" cy="16" r="5" fill="currentColor" />
      <circle cx="5.6" cy="22" r="2.1" fill="currentColor" />
    </svg>
  );
}

/** Mark plus the serif wordmark. */
export function Logo({ className, markClassName }: { className?: string; markClassName?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark className={cn("text-primary", markClassName)} />
      <span className="font-serif text-[1.3rem] font-semibold leading-none tracking-[-0.02em]">Autonoetic</span>
    </span>
  );
}
