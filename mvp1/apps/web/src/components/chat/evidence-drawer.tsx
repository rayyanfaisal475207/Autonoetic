"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, FileX2, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { UndoRating } from "@/components/feedback/undo-rating";
import { InfoTypeBadge, Markers } from "@/components/memory/info-type";
import { EvidenceQuote } from "@/components/memory-ui/evidence-quote";
import { SourceTile } from "@/components/memory-ui/source";
import { Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, ApiError, describeError, type FeedbackOut, type InspectedEvidence, sendFeedback, unwrap } from "@/lib/api";
import { RATING_TEXT, undoneText } from "@/lib/feedback";
import { formatWhen } from "@/lib/memory";

export interface EvidenceTarget {
  kind: "chunk" | "fact_version" | "calendar_event" | "commitment" | "goal";
  ref: string;
  label: string; // "Citation 1"
  messageId?: string; // to ask whether the citation was relevant
}

/** What the statement is, by evidence kind. */
const STATEMENT_KIND: Record<EvidenceTarget["kind"], string> = {
  chunk: "Passage: ",
  fact_version: "Fact: ",
  calendar_event: "Event: ",
  commitment: "Commitment: ",
  goal: "Goal: ",
};

function Span({ span }: { span: NonNullable<InspectedEvidence["spans"]>[number] }) {
  const mark = useRef<HTMLElement>(null);
  useEffect(() => {
    mark.current?.scrollIntoView?.({ block: "center" });
  }, []);
  return (
    <EvidenceQuote
      sourceType="document"
      title={span.title}
      meta={
        <>
          Version {span.version_no}
          {span.page ? ` · page ${span.page}` : ""} · added {formatWhen(span.added_at)}
        </>
      }
      badges={span.is_current_version ? <Badge tone="good">Current version</Badge> : <Badge tone="earlier">Earlier version</Badge>}
      text={span.text}
      highlightStart={span.highlight_start}
      highlightEnd={span.highlight_end}
      markRef={mark}
    />
  );
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Tab and Shift+Tab wrap inside the open inspector instead of leaving for the browser's own
 * controls (WAI-ARIA modal dialog pattern). */
export function keepFocusInside(event: React.KeyboardEvent, node: HTMLElement | null) {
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

/** The right-hand sheet both the inspector and the Why panel use (plan §5.2: 480 px). */
export const SHEET_CLASSES =
  "m-0 ml-auto h-full max-h-none w-full max-w-[480px] border-l bg-popover p-0 text-popover-foreground shadow-lg backdrop:bg-[oklch(0.2_0.02_265/0.45)] backdrop:backdrop-blur-[2px]";

function Relevance({ target }: { target: EvidenceTarget & { messageId: string } }) {
  const [answered, setAnswered] = useState<FeedbackOut | null>(null);
  const [undone, setUndone] = useState<string | null>(null);
  const relevant = useMutation({
    mutationFn: (feedback: "relevant" | "not_relevant") =>
      sendFeedback({
        target_type: "citation",
        target_id: target.messageId,
        citation_ref: target.ref,
        feedback_type: feedback,
      }),
    onSuccess: (out) => {
      setAnswered(out);
      setUndone(null);
    },
  });
  return (
    <div className="sticky bottom-0 -mx-6 mt-auto flex flex-wrap items-center gap-2 border-t bg-popover px-6 py-4 text-sm">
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
          <span id="relevant-q" className="text-muted-foreground">
            Is this citation relevant?
          </span>
          <Button size="sm" variant="outline" aria-describedby="relevant-q" disabled={relevant.isPending}
            onClick={() => relevant.mutate("relevant")}>
            <ThumbsUp aria-hidden />
            Yes
          </Button>
          <Button size="sm" variant="outline" aria-describedby="relevant-q" disabled={relevant.isPending}
            onClick={() => relevant.mutate("not_relevant")}>
            <ThumbsDown aria-hidden />
            No
          </Button>
        </>
      )}
      {relevant.isError ? <p role="alert" className="text-destructive">{describeError(relevant.error)}</p> : null}
    </div>
  );
}

/** One piece of evidence, fetched when shown and never cached. Keyed by its ref, so moving to
 * another citation starts its relevance question afresh. */
function Inspected({ target }: { target: EvidenceTarget }) {
  const evidence = useQuery({
    queryKey: ["evidence", target.kind, target.ref],
    queryFn: () =>
      unwrap(
        api().GET("/api/v1/evidence/{evidence_kind}/{evidence_ref}", {
          params: { path: { evidence_kind: target.kind, evidence_ref: target.ref } },
        }),
      ),
    gcTime: 0,
    staleTime: 0,
    retry: false,
  });
  const gone = evidence.error instanceof ApiError && evidence.error.status === 404;
  return (
    <>
      {evidence.isPending ? <Pending label="Loading evidence" /> : null}
      {gone ? (
        <div role="status" className="flex items-start gap-3 rounded-lg border border-dashed bg-surface-sunken p-4 text-sm">
          <FileX2 aria-hidden className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
          <p>This evidence is no longer available. Its source was deleted or can no longer be used.</p>
        </div>
      ) : null}
      {evidence.isError && !gone ? (
        <p role="alert" className="text-sm text-destructive">
          {describeError(evidence.error)}
        </p>
      ) : null}
      {evidence.isSuccess ? (
        <div className="flex flex-col gap-4">
          {evidence.data.info_type || evidence.data.markers?.length ? (
            <p className="flex flex-wrap items-center gap-1.5 text-sm" aria-label="What kind of information this is">
              <InfoTypeBadge infoType={evidence.data.info_type} />
              <Markers markers={evidence.data.markers ?? []} />
            </p>
          ) : null}
          {evidence.data.statement ? (
            <p className="rounded-lg bg-primary-soft px-4 py-3 text-sm text-primary-soft-foreground">
              <span className="font-medium">{STATEMENT_KIND[evidence.data.kind]}</span>
              {evidence.data.statement}
            </p>
          ) : null}
          {evidence.data.kind === "calendar_event" ? (
            <div className="flex gap-3 rounded-lg border bg-card p-4 shadow-xs">
              <SourceTile type="calendar" />
              <dl className="grid flex-1 grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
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
            </div>
          ) : null}
          {evidence.data.kind === "commitment" || evidence.data.kind === "goal" ? (
            <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 rounded-lg border bg-card p-4 text-sm shadow-xs">
              <dt className="text-muted-foreground">Status</dt>
              <dd>{evidence.data.status}</dd>
              {evidence.data.due ? (
                <>
                  <dt className="text-muted-foreground">{evidence.data.kind === "goal" ? "Target date" : "Due"}</dt>
                  <dd>{formatWhen(evidence.data.due) ?? evidence.data.due}</dd>
                </>
              ) : null}
            </dl>
          ) : null}
          {(evidence.data.spans ?? []).map((span, index) => (
            <Span key={`${span.document_id}-${index}`} span={span} />
          ))}
        </div>
      ) : null}
      {target.messageId && evidence.isSuccess ? <Relevance target={{ ...target, messageId: target.messageId }} /> : null}
    </>
  );
}

/**
 * The evidence inspector (wireframe §5): a right-hand sheet. Each item is fetched when shown and
 * never cached, so text from a deleted or no-longer-eligible source is never shown again. With
 * `siblings` (every citation of one answer) it steps between them.
 */
export function EvidenceDrawer({
  target,
  onClose,
  siblings,
  onNavigate,
}: {
  target: EvidenceTarget | null;
  onClose: () => void;
  siblings?: EvidenceTarget[];
  onNavigate?: (target: EvidenceTarget) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (target && !node.open) node.showModal?.();
    if (!target && node.open) node.close();
  }, [target]);

  const index = target && siblings ? siblings.findIndex((s) => s.ref === target.ref && s.kind === target.kind) : -1;
  const stepping = index >= 0 && siblings!.length > 1 && onNavigate;
  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onKeyDown={(event) => keepFocusInside(event, dialog.current)}
      aria-labelledby="evidence-title"
      className={SHEET_CLASSES}
    >
      {target ? (
        <div className="flex h-full animate-slide-in-right flex-col gap-5 overflow-auto px-6 pt-5">
          <div className="flex items-start justify-between gap-4">
            <div className="flex flex-col gap-0.5">
              <span className="text-caption font-medium tracking-wide text-evidence uppercase">Source</span>
              <h2 id="evidence-title" className="font-serif text-h3 text-foreground">
                Evidence · {target.label}
              </h2>
            </div>
            <Button variant="ghost" size="icon" aria-label="Close evidence" onClick={onClose}>
              <X aria-hidden />
            </Button>
          </div>
          {stepping ? (
            <div className="-mt-2 flex items-center justify-between gap-2 text-small text-muted-foreground">
              <span className="tabular">
                {index + 1} of {siblings!.length} sources
              </span>
              <span className="flex gap-1">
                <Button size="sm" variant="ghost" disabled={index === 0} aria-label="Previous source"
                  onClick={() => onNavigate!(siblings![index - 1]!)}>
                  <ChevronLeft aria-hidden />
                </Button>
                <Button size="sm" variant="ghost" disabled={index === siblings!.length - 1} aria-label="Next source"
                  onClick={() => onNavigate!(siblings![index + 1]!)}>
                  <ChevronRight aria-hidden />
                </Button>
              </span>
            </div>
          ) : null}
          <Inspected key={`${target.kind}:${target.ref}`} target={target} />
          <div aria-hidden className="h-1 shrink-0" />
        </div>
      ) : null}
    </dialog>
  );
}
