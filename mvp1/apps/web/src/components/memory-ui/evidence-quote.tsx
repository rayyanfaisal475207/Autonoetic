import type { ReactNode, Ref } from "react";

import { SourceTile } from "@/components/memory-ui/source";
import { cn } from "@/lib/utils";

/**
 * A source speaking (plan §5.2): a header with its icon, title and where in it the span is, then
 * the quoted text in the serif with the cited span highlighted exactly (char start..end).
 */
export function EvidenceQuote({
  sourceType,
  title,
  meta,
  badges,
  text,
  highlightStart,
  highlightEnd,
  markRef,
  action,
  footer,
  className,
  quoteClassName,
}: {
  sourceType?: string | null;
  title: ReactNode;
  meta?: ReactNode;
  badges?: ReactNode;
  text?: string | null;
  highlightStart?: number | null;
  highlightEnd?: number | null;
  markRef?: Ref<HTMLElement>;
  action?: ReactNode;
  footer?: ReactNode;
  className?: string;
  quoteClassName?: string;
}) {
  const hasSpan =
    text != null && highlightStart != null && highlightEnd != null && highlightEnd > highlightStart;
  return (
    <figure className={cn("flex flex-col gap-3 rounded-lg border bg-card p-4 shadow-xs", className)}>
      <figcaption className="flex items-start gap-3">
        <SourceTile type={sourceType} />
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="font-medium text-foreground">{title}</span>
            {badges}
          </div>
          {meta ? <span className="text-small text-muted-foreground">{meta}</span> : null}
        </div>
        {action ? <div className="shrink-0">{action}</div> : null}
      </figcaption>
      {text != null ? (
        <blockquote
          className={cn(
            "max-h-72 overflow-auto rounded-md border-l-2 border-evidence/50 bg-surface-sunken px-4 py-3 font-serif text-[0.9375rem] leading-relaxed whitespace-pre-wrap text-foreground",
            quoteClassName,
          )}
        >
          {hasSpan ? (
            <>
              {text.slice(0, highlightStart!)}
              <mark ref={markRef}>{text.slice(highlightStart!, highlightEnd!)}</mark>
              {text.slice(highlightEnd!)}
            </>
          ) : (
            text
          )}
        </blockquote>
      ) : null}
      {footer}
    </figure>
  );
}
