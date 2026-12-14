"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { UndoRating } from "@/components/feedback/undo-rating";
import { InfoTypeBadge, Markers } from "@/components/memory/info-type";
import { Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, ApiError, describeError, type FeedbackOut, type InspectedEvidence, sendFeedback, unwrap } from "@/lib/api";
import { RATING_TEXT, undoneText } from "@/lib/feedback";
import { formatWhen } from "@/lib/memory";

export interface EvidenceTarget {
  kind: "chunk" | "fact_version" | "calendar_event";
  ref: string;
  label: string; // "Citation 1"
  messageId?: string; // to ask whether the citation was relevant
}

function Span({ span }: { span: NonNullable<InspectedEvidence["spans"]>[number] }) {
  const before = span.text.slice(0, span.highlight_start);
  const marked = span.text.slice(span.highlight_start, span.highlight_end);
  const after = span.text.slice(span.highlight_end);
  const mark = useRef<HTMLElement>(null);
  useEffect(() => {
    mark.current?.scrollIntoView?.({ block: "center" });
  }, []);
  return (
    <figure className="flex flex-col gap-2">
      <figcaption className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">{span.title}</span>
        <span className="text-muted-foreground">
          version {span.version_no}
          {span.page ? ` · page ${span.page}` : ""} · added {formatWhen(span.added_at)}
        </span>
        {span.is_current_version ? <Badge tone="good">Current version</Badge> : <Badge>Earlier version</Badge>}
      </figcaption>
      <blockquote className="max-h-72 overflow-auto rounded-md border bg-muted/40 p-3 text-sm leading-relaxed whitespace-pre-wrap">
        {before}
        <mark ref={mark} className="rounded bg-yellow-200 px-0.5 text-foreground dark:bg-yellow-700">
          {marked}
        </mark>
        {after}
      </blockquote>
    </figure>
  );
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Tab and Shift+Tab wrap inside the open inspector instead of leaving for the browser's own
 * controls (WAI-ARIA modal dialog pattern). */
function keepFocusInside(event: React.KeyboardEvent, node: HTMLElement | null) {
  if (event.key !== "Tab" || !node) return;
  const items = Array.from(node.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.getClientRects().length > 0);
  if (items.length === 0) return;
  const first = items[0]!;
  const last = items[items.length - 1]!;
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

/**
 * The evidence inspector (wireframe §5): fetched when opened and never cached, so text from a
 * deleted or no-longer-eligible source is never shown again.
 */
export function EvidenceDrawer({ target, onClose }: { target: EvidenceTarget | null; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [answered, setAnswered] = useState<FeedbackOut | null>(null);
  const [undone, setUndone] = useState<string | null>(null);
  const evidence = useQuery({
    queryKey: ["evidence", target?.kind, target?.ref],
    queryFn: () =>
      unwrap(
        api().GET("/api/v1/evidence/{evidence_kind}/{evidence_ref}", {
          params: { path: { evidence_kind: target!.kind, evidence_ref: target!.ref } },
        }),
      ),
    enabled: target !== null,
    gcTime: 0,
    staleTime: 0,
    retry: false,
  });
  const relevant = useMutation({
    mutationFn: (feedback: "relevant" | "not_relevant") =>
      sendFeedback({
        target_type: "citation",
        target_id: target!.messageId!,
        citation_ref: target!.ref,
        feedback_type: feedback,
      }),
    onSuccess: (out) => {
      setAnswered(out);
      setUndone(null);
    },
  });

  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (target && !node.open) {
      setAnswered(null);
      setUndone(null);
      node.showModal?.();
    }
    if (!target && node.open) node.close();
  }, [target]);

  const gone = evidence.error instanceof ApiError && evidence.error.status === 404;
  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onKeyDown={(event) => keepFocusInside(event, dialog.current)}
      aria-labelledby="evidence-title"
      className="m-0 ml-auto h-full max-h-none w-full max-w-xl bg-background p-0 text-foreground backdrop:bg-black/40"
    >
      {target ? (
        <div className="flex h-full flex-col gap-4 overflow-auto p-6">
          <div className="flex items-start justify-between gap-4">
            <h2 id="evidence-title" className="text-lg font-semibold">
              Evidence · {target.label}
            </h2>
            <Button variant="ghost" size="sm" aria-label="Close evidence" onClick={onClose}>
              <X aria-hidden className="size-4" />
            </Button>
          </div>
          {evidence.isPending ? <Pending label="Loading evidence" /> : null}
          {gone ? (
            <p role="status" className="rounded-md border p-4 text-sm">
              This evidence is no longer available. Its source was deleted or can no longer be used.
            </p>
          ) : null}
          {evidence.isError && !gone ? (
            <p role="alert" className="text-sm text-destructive">
              {describeError(evidence.error)}
            </p>
          ) : null}
          {evidence.isSuccess ? (
            <div className="flex flex-col gap-4">
              {evidence.data.info_type || evidence.data.markers?.length ? (
                <p className="flex flex-wrap items-center gap-1 text-sm" aria-label="What kind of information this is">
                  <InfoTypeBadge infoType={evidence.data.info_type} />
                  <Markers markers={evidence.data.markers ?? []} />
                </p>
              ) : null}
              {evidence.data.statement ? (
                <p className="text-sm">
                  <span className="font-medium">{evidence.data.kind === "calendar_event" ? "Event: " : "Fact: "}</span>
                  {evidence.data.statement}
                </p>
              ) : null}
              {evidence.data.kind === "calendar_event" ? (
                <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
                  <dt className="text-muted-foreground">Calendar</dt>
                  <dd>{evidence.data.calendar}</dd>
                  <dt className="text-muted-foreground">Starts</dt>
                  <dd>{formatWhen(evidence.data.starts) ?? evidence.data.starts}</dd>
                  {evidence.data.location ? (
                    <>
                      <dt className="text-muted-foreground">Where</dt>
                      <dd>{evidence.data.location}</dd>
                    </>
                  ) : null}
                  <dt className="text-muted-foreground">Status</dt>
                  <dd>{evidence.data.event_status}</dd>
                </dl>
              ) : null}
              {(evidence.data.spans ?? []).map((span, index) => (
                <Span key={`${span.document_id}-${index}`} span={span} />
              ))}
            </div>
          ) : null}
          {target.messageId && evidence.isSuccess ? (
            <div className="mt-auto flex flex-wrap items-center gap-2 border-t pt-4 text-sm">
              {answered ? (
                <>
                  <p role="status">Thanks, noted: {RATING_TEXT[answered.feedback_type] ?? answered.feedback_type}.</p>
                  <UndoRating
                    rating={answered}
                    what="this citation"
                    onUndone={(restored) => {
                      setAnswered(null);
                      setUndone(undoneText(restored, "this citation"));
                    }}
                  />
                </>
              ) : (
                <>
                  {undone ? <p role="status">{undone}</p> : null}
                  <span id="relevant-q">Is this citation relevant?</span>
                  <Button size="sm" variant="outline" aria-describedby="relevant-q" disabled={relevant.isPending}
                    onClick={() => relevant.mutate("relevant")}>
                    Yes
                  </Button>
                  <Button size="sm" variant="outline" aria-describedby="relevant-q" disabled={relevant.isPending}
                    onClick={() => relevant.mutate("not_relevant")}>
                    No
                  </Button>
                </>
              )}
              {relevant.isError ? <p role="alert" className="text-destructive">{describeError(relevant.error)}</p> : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </dialog>
  );
}
