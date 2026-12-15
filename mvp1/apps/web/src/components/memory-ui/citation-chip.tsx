"use client";

import type { ComponentProps, ReactNode } from "react";

import { SourceIcon } from "@/components/memory-ui/source";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

export interface CitationPreview {
  title: string;
  date?: string | null;
  text?: string | null;
}

/** First 140 characters of a span, cut at a word. */
export function previewText(text: string, max = 140): string {
  const clean = text.replace(/\s+/g, " ").trim();
  if (clean.length <= max) return clean;
  const cut = clean.slice(0, max);
  return `${cut.slice(0, Math.max(cut.lastIndexOf(" "), max - 20))}…`;
}

const chip =
  "inline-flex h-5 min-w-5 items-center justify-center gap-0.5 rounded-[5px] border border-evidence/30 bg-evidence-soft px-1 align-[0.12em] font-sans text-[0.6875rem] font-semibold leading-none text-evidence tabular transition-colors duration-150 hover:border-evidence hover:bg-evidence hover:text-card focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

/**
 * A citation `[1]` in source teal: Enter or a click opens the evidence; hover or focus previews
 * it when a preview is known (plan §5.2). The caller gives the accessible name, which says
 * what the chip opens ("Citation 1: open the evidence").
 */
export function CitationChip({
  label,
  sourceType,
  preview,
  className,
  children,
  ...props
}: Omit<ComponentProps<"button">, "children"> & {
  label: ReactNode;
  sourceType?: string | null;
  preview?: CitationPreview | null;
  children?: ReactNode;
}) {
  const button = (
    <button type="button" className={cn(chip, className)} {...props}>
      {sourceType ? <SourceIcon type={sourceType} className="size-3 text-current" /> : null}
      <span>{label}</span>
      {children}
    </button>
  );
  if (!preview) return button;
  return (
    <TooltipProvider delayDuration={250} skipDelayDuration={100}>
      <Tooltip>
        <TooltipTrigger asChild>{button}</TooltipTrigger>
        <TooltipContent side="top" align="start">
          <span className="flex items-center gap-1.5 font-medium">
            {sourceType ? <SourceIcon type={sourceType} className="size-3.5" /> : null}
            {preview.title}
            {preview.date ? <span className="font-normal text-muted-foreground">· {preview.date}</span> : null}
          </span>
          {preview.text ? (
            <span className="mt-1 block font-serif text-[0.8125rem] leading-snug text-muted-foreground">
              “{previewText(preview.text)}”
            </span>
          ) : null}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
