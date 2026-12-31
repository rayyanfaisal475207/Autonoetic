"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useId, useState } from "react";

import { UndoRating } from "@/components/feedback/undo-rating";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { describeError, type FeedbackOut, queryKeys, sendFeedback, type Suggestion } from "@/lib/api";
import { RATING_TEXT, undoneText } from "@/lib/feedback";
import { DISMISS_REASONS, type DismissReason, statusText } from "@/lib/suggestions";

type Outcome =
  | { feedback: "accept" }
  | { feedback: "not_now" }
  | { feedback: "reject" }
  | { feedback: "dismiss"; reason: DismissReason };

const DONE_TEXT: Record<Outcome["feedback"], string> = {
  accept: "Marked as acted on.",
  not_now: "Okay, not now. It may come back in a few hours if it still matters.",
  reject: "Noted: not useful. It won't be shown again for the same situation.",
  dismiss: "Okay, this won't be suggested again.",
};

/**
 * A feed item's suggestion controls (wireframe §23; REQ-4.15-15, REQ-4.17-02, -03): its outcome
 * so far, then act, not now, not useful or don't suggest this (with the reason), and "Was this
 * convincing?" with Yes, Partly or No, undoable for ten minutes. Typed feedback only.
 */
export function SuggestionControls({ suggestion }: { suggestion: Suggestion }) {
  const queryClient = useQueryClient();
  const id = useId();
  const [choosing, setChoosing] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [rated, setRated] = useState<FeedbackOut | null>(null);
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
      if (o.feedback === "dismiss" && o.reason === "too_many") void queryClient.invalidateQueries({ queryKey: queryKeys.profile });
    },
  });
  const trust = useMutation({
    mutationFn: (feedback: "convincing" | "partial" | "not_convincing") =>
      sendFeedback({ target_type: "suggestion", target_id: suggestion.id, feedback_type: feedback }),
    onSuccess: (out) => {
      setRated(out);
      setUndone(null);
    },
  });
  const status = statusText(suggestion);
  const open = suggestion.status === "shown" && !done;
  return (
    <div className="flex flex-col gap-2">
      {suggestion.status !== "shown" ? (
        <p className="flex items-center gap-2 text-small text-muted-foreground">
          Outcome: <Badge tone={status.tone}>{status.text}</Badge>
        </p>
      ) : null}
      {done ? (
        <p role="status" className="text-sm">
          {done}
        </p>
      ) : null}
      {open ? (
        <div className="flex flex-wrap gap-1">
          {suggestion.action_href && suggestion.action_label ? (
            <Button asChild size="sm" variant="primary">
              <Link href={suggestion.action_href} onClick={() => outcome.mutate({ feedback: "accept" })}>
                {suggestion.action_label}
              </Link>
            </Button>
          ) : null}
          <Button size="sm" variant="outline" disabled={outcome.isPending} onClick={() => outcome.mutate({ feedback: "not_now" })}>
            Not now
          </Button>
          <Button size="sm" variant="ghost" disabled={outcome.isPending} onClick={() => outcome.mutate({ feedback: "reject" })}>
            Not useful
          </Button>
          <Button size="sm" variant="ghost" aria-expanded={choosing} aria-controls={`${id}-dismiss`} onClick={() => setChoosing((v) => !v)}>
            Don&apos;t suggest this
          </Button>
        </div>
      ) : null}
      {choosing && open ? (
        <fieldset id={`${id}-dismiss`} className="flex flex-col gap-2 rounded-lg border bg-surface-sunken p-3">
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
      {outcome.isError ? <p role="alert" className="text-sm text-destructive">{describeError(outcome.error)}</p> : null}
      <div className="flex flex-wrap items-center gap-1 text-sm">
        {rated ? (
          <>
            <p role="status">Thanks, noted: {RATING_TEXT[rated.feedback_type] ?? rated.feedback_type}.</p>
            <UndoRating
              rating={rated}
              what="this suggestion"
              onUndone={(restored) => {
                setRated(null);
                setUndone(undoneText(restored, "this suggestion"));
              }}
            />
          </>
        ) : (
          <>
            {undone ? <p role="status" className="mr-2">{undone}</p> : null}
            <span id={`${id}-convincing`} className="mr-1 text-muted-foreground">
              Was this convincing?
            </span>
            {(
              [
                ["convincing", "Yes"],
                ["partial", "Partly"],
                ["not_convincing", "No"],
              ] as const
            ).map(([value, label]) => (
              <Button key={value} size="sm" variant="ghost" aria-describedby={`${id}-convincing`} disabled={trust.isPending}
                onClick={() => trust.mutate(value)}>
                {label}
              </Button>
            ))}
          </>
        )}
        {trust.isError ? <p role="alert" className="text-destructive">{describeError(trust.error)}</p> : null}
      </div>
    </div>
  );
}
