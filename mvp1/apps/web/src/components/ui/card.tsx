import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/** A surface: hairline border plus soft depth (in dark mode, a lighter top edge instead). */
export function Card({ className, interactive = false, ...props }: ComponentProps<"section"> & { interactive?: boolean }) {
  return (
    <section
      className={cn(
        "rounded-lg border bg-card text-card-foreground shadow-xs [box-shadow:var(--elevation-xs),inset_0_1px_0_var(--edge-top)]",
        interactive &&
          "transition-[box-shadow,transform,border-color] duration-150 ease-soft hover:-translate-y-px hover:border-primary/30 hover:[box-shadow:var(--elevation-md),inset_0_1px_0_var(--edge-top)]",
        className,
      )}
      {...props}
    />
  );
}

export function CardHeader({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("flex flex-col gap-1.5 p-5", className)} {...props} />;
}

export function CardTitle({ className, ...props }: ComponentProps<"h2">) {
  return <h2 className={cn("text-h3 font-semibold tracking-[-0.005em]", className)} {...props} />;
}

export function CardDescription({ className, ...props }: ComponentProps<"p">) {
  return <p className={cn("text-sm text-muted-foreground", className)} {...props} />;
}

/** Right-aligned actions in a card header. */
export function CardAction({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("ml-auto flex shrink-0 items-center gap-2", className)} {...props} />;
}

export function CardContent({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("p-5 pt-0", className)} {...props} />;
}

export function CardFooter({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("flex items-center gap-2 border-t px-5 py-3", className)} {...props} />;
}
