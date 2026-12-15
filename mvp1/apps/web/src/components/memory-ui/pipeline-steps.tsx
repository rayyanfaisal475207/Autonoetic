import { Check, Loader2, X } from "lucide-react";

import { cn } from "@/lib/utils";

export const DOCUMENT_STEPS = ["Uploaded", "Parsed", "Extracted", "Indexed"] as const;

/**
 * A document's processing as steps (plan §5.2): done steps are checked, the current one turns,
 * and a failure is shown inline at the step where it happened.
 */
export function PipelineSteps({
  steps = DOCUMENT_STEPS,
  current,
  failed = false,
  label = "Processing",
  className,
}: {
  steps?: readonly string[];
  /** Index of the step in progress; steps.length when everything is done. */
  current: number;
  failed?: boolean;
  label?: string;
  className?: string;
}) {
  return (
    <ol aria-label={label} className={cn("flex flex-wrap items-center gap-x-1.5 gap-y-1 text-caption", className)}>
      {steps.map((step, index) => {
        const done = index < current;
        const active = index === current && !failed;
        const broken = index === current && failed;
        return (
          <li
            key={step}
            aria-current={active || broken ? "step" : undefined}
            className={cn(
              "inline-flex items-center gap-1",
              done && "text-state-current",
              active && "font-medium text-primary",
              broken && "font-medium text-state-conflict",
              !done && !active && !broken && "text-muted-foreground",
            )}
          >
            <span
              aria-hidden
              className={cn(
                "inline-flex size-4 items-center justify-center rounded-full border",
                done && "border-transparent bg-state-current-soft",
                active && "border-primary/40 bg-primary-soft",
                broken && "border-transparent bg-state-conflict-soft",
              )}
            >
              {done ? <Check className="size-2.5" strokeWidth={3} /> : null}
              {active ? <Loader2 className="size-2.5 animate-spin" strokeWidth={3} /> : null}
              {broken ? <X className="size-2.5" strokeWidth={3} /> : null}
            </span>
            <span>
              {step}
              {done ? <span className="sr-only"> (done)</span> : null}
              {active ? <span className="sr-only"> (in progress)</span> : null}
              {broken ? <span className="sr-only"> (failed)</span> : null}
            </span>
            {index < steps.length - 1 ? <span aria-hidden className="ml-0.5 h-px w-3 bg-border" /> : null}
          </li>
        );
      })}
    </ol>
  );
}
