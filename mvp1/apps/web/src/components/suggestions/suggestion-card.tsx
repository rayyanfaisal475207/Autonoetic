"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Lightbulb } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { EvidenceDrawer, type EvidenceTarget } from "@/components/chat/evidence-drawer";
import { UndoRating } from "@/components/feedback/undo-rating";
import { CitationChip } from "@/components/memory-ui/citation-chip";
import { PanelError, Pending } from "@/components/panel-state";
import { Button } from "@/components/ui/button";
import { api, describeError, type FeedbackOut, queryKeys, sendFeedback, type Suggestion, unwrap } from "@/lib/api";
import { RATING_TEXT, undoneText } from "@/lib/feedback";
import { DISMISS_REASONS, type DismissReason, noCardText, RULE_TEXT, topReasons } from "@/lib/suggestions";
import { cn } from "@/lib/utils";

type Outcome = { feedback: "accept" } | { feedback: "snooze" } | { feedback: "dismiss"; reason: DismissReason };

const DONE_TEXT: Record<Outcome["feedback"], string> = {
  accept: "Marked as acted on.",
  snooze: "Okay, not now. It may come back in a day.",
  dismiss: "Okay, this won't be suggested again.",
};

/** The suggestion card (wireframe §7): a "Why now" line, at least one citation, and typed
 * feedback for the outcome and for trust. ``hero`` is the larger look of the Suggestions
 * page (plan §7.9); Home keeps the compact card. */
export function SuggestionView({ suggestion, hero = false }: { suggestion: Suggestion; hero?: boolean }) {
  const queryClient = useQueryClient();
  const [target, setTarget] = useState<EvidenceTarget | null>(null);
  const [choosing, setChoosing] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [trusted, setTrusted] = useState<FeedbackOut | null>(null);
  const [undone, setUndone] = useState<string | null>(null);

  const outcome = useMutation({
    mutationFn: (o: Outcome) =>
      sendFeedback({
        target_type: "suggestion",
        target_id: suggestion.id,
        feedback_type: o.feedback,
        ...(o.feedback === "dismiss" ? { reason: o.reason } : {}),
      }),
    onSuccess: (_, o) => {
      setDone(DONE_TEXT[o.feedback]);
      setChoosing(false);
      void queryClient.invalidateQueries({ queryKey: queryKeys.suggestions });
      if (o.feedback === "dismiss" && o.reason === "too_many") {
        void queryClient.invalidateQueries({ queryKey: queryKeys.profile });
      }
    },
  });
  const trust = useMutation({
    mutationFn: (feedback: "convincing" | "not_convincing") =>
      sendFeedback({ target_type: "suggestion", target_id: suggestion.id, feedback_type: feedback }),
    onSuccess: (out) => {
      setTrusted(out);
      setUndone(null);
    },
  });

  return (
    <section
      aria-labelledby={`suggestion-${suggestion.id}`}
      className={cn(
        "flex flex-col gap-3 rounded-lg border bg-card p-4",
        hero && "relative gap-4 overflow-hidden rounded-xl p-6 shadow-sm before:absolute before:inset-x-0 before:top-0 before:h-1 before:bg-primary sm:p-7",
      )}
    >
      <p
        className={cn(
          "text-xs font-medium tracking-wide text-muted-foreground uppercase",
          hero && "flex items-center gap-1.5 text-caption tracking-[0.08em] text-primary",
        )}
      >
        {hero ? <Lightbulb aria-hidden className="size-3.5" /> : null}
        Suggestion · {RULE_TEXT[suggestion.rule]}
      </p>
      <h2 id={`suggestion-${suggestion.id}`} className={hero ? "font-serif text-[1.5rem] leading-tight font-semibold text-balance" : "text-base font-semibold"}>
        {suggestion.title}
      </h2>
      <p className={hero ? "text-answer" : "text-sm"}>
        {suggestion.body}{" "}
        {suggestion.citations.map((c, i) =>
          hero ? (
            <CitationChip
              key={`${c.evidence_kind}-${c.evidence_ref}`}
              label={i + 1}
              sourceType={c.evidence_kind === "calendar_event" ? "calendar" : null}
              onClick={() => setTarget({ kind: c.evidence_kind, ref: c.evidence_ref, label: `Citation ${i + 1}` })}
              aria-label={`Citation ${i + 1}: ${c.label}`}
              className="mx-0.5"
            />
          ) : (
          <button
            key={`${c.evidence_kind}-${c.evidence_ref}`}
            type="button"
            onClick={() => setTarget({ kind: c.evidence_kind, ref: c.evidence_ref, label: `Citation ${i + 1}` })}
            aria-label={`Citation ${i + 1}: ${c.label}`}
            className="mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded border px-1 align-baseline text-xs font-medium hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {i + 1}
          </button>
          ),
        )}
      </p>
      <p
        className={cn(
          "text-sm text-muted-foreground",
          hero && "flex w-fit items-center gap-2 rounded-lg bg-state-possible-soft px-3 py-2 text-foreground",
        )}
      >
        {hero ? <Clock aria-hidden className="size-4 shrink-0 text-state-possible" /> : null}
        {suggestion.why_now}
      </p>
      {topReasons(suggestion.why).length > 0 ? (
        <details className="text-sm text-muted-foreground">
          <summary className="cursor-pointer w-fit">Why this suggestion</summary>
          <p className="mt-1">Mostly: {topReasons(suggestion.why).join(", ")}.</p>
          {suggestion.why_not ? (
            <p className="mt-1">
              Chosen over another option that scored lower on{" "}
              {suggestion.why_not.losing_factors.map((f) => f.factor.replaceAll("_", " ")).join(", ")}.
            </p>
          ) : null}
        </details>
      ) : null}

      {done ? (
        <p role="status" className="text-sm">
          {done}
        </p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {suggestion.action_href && suggestion.action_label ? (
            <Button asChild size="sm">
              <Link href={suggestion.action_href} onClick={() => outcome.mutate({ feedback: "accept" })}>
                {suggestion.action_label}
              </Link>
            </Button>
          ) : null}
          <Button size="sm" variant="outline" disabled={outcome.isPending} onClick={() => outcome.mutate({ feedback: "snooze" })}>
            Not now
          </Button>
          <Button
            size="sm"
            variant="outline"
            aria-expanded={choosing}
            aria-controls={`dismiss-${suggestion.id}`}
            onClick={() => setChoosing((v) => !v)}
          >
            Don&apos;t suggest this
          </Button>
        </div>
      )}
      {choosing && !done ? (
        <fieldset id={`dismiss-${suggestion.id}`} className={cn("flex flex-col gap-2 rounded-md border p-3", hero && "rounded-lg bg-surface-sunken")}>
          <legend className="px-1 text-sm font-medium">Why not?</legend>
          <div className="flex flex-wrap gap-2">
            {DISMISS_REASONS.map((r) => (
              <Button key={r.id} size="sm" variant="outline" disabled={outcome.isPending}
                onClick={() => outcome.mutate({ feedback: "dismiss", reason: r.id })}>
                {r.label}
              </Button>
            ))}
          </div>
        </fieldset>
      ) : null}
      {outcome.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {describeError(outcome.error)}
        </p>
      ) : null}

      <div className="flex flex-wrap items-center gap-2 border-t pt-3 text-sm">
        {trusted ? (
          <>
            <p role="status">Thanks, noted: {RATING_TEXT[trusted.feedback_type] ?? trusted.feedback_type}.</p>
            <UndoRating
              rating={trusted}
              what="this suggestion"
              onUndone={(restored) => {
                setTrusted(null);
                setUndone(undoneText(restored, "this suggestion"));
              }}
            />
          </>
        ) : (
          <>
            {undone ? <p role="status">{undone}</p> : null}
            <span id={`convincing-${suggestion.id}`}>Was this convincing?</span>
            <Button size="sm" variant="ghost" aria-describedby={`convincing-${suggestion.id}`} disabled={trust.isPending}
              onClick={() => trust.mutate("convincing")}>
              Yes
            </Button>
            <Button size="sm" variant="ghost" aria-describedby={`convincing-${suggestion.id}`} disabled={trust.isPending}
              onClick={() => trust.mutate("not_convincing")}>
              No
            </Button>
          </>
        )}
        {trust.isError ? <p role="alert" className="text-destructive">{describeError(trust.error)}</p> : null}
      </div>
      <EvidenceDrawer target={target} onClose={() => setTarget(null)} />
    </section>
  );
}

/** This session's card. On Home it stays silent when there is none (silence is the default);
 * on the Suggestions page it says why. */
export function SuggestionCard({ explainEmpty = false, hero = false }: { explainEmpty?: boolean; hero?: boolean }) {
  const current = useQuery({
    queryKey: queryKeys.suggestion,
    queryFn: () => unwrap(api().GET("/api/v1/suggestions/current")),
  });
  if (current.isPending) return explainEmpty ? <Pending label="Checking for a suggestion" /> : null;
  if (current.isError) {
    return explainEmpty ? <PanelError error={current.error} onRetry={() => void current.refetch()} /> : null;
  }
  if (current.data.suggestion) return <SuggestionView suggestion={current.data.suggestion} hero={hero} />;
  return explainEmpty ? (
    <p
      role="status"
      className={cn(
        "rounded-lg border p-4 text-sm text-muted-foreground",
        hero && "flex items-center gap-3 rounded-xl border-dashed bg-surface-sunken/60 px-5 py-6",
      )}
    >
      {hero ? (
        <span aria-hidden className="flex size-9 shrink-0 items-center justify-center rounded-full bg-card text-muted-foreground shadow-xs">
          <Lightbulb className="size-4" />
        </span>
      ) : null}
      {noCardText(current.data.reason)}
    </p>
  ) : null;
}
