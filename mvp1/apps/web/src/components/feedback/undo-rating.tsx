"use client";

import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { canUndoRating, describeError, type FeedbackOut, undoFeedback } from "@/lib/api";

const MAX_TIMEOUT_MS = 2_147_483_647; // setTimeout's largest delay

/** "Undo" next to a rating, for the ten minutes it can be undone (MVP2 10). Undoing restores
 * the rating it replaced, or none: `onUndone` gets that rating's label (or null). The API
 * decides the window; the button hides itself when it ends. */
export function UndoRating({
  rating,
  what,
  onUndone,
}: {
  rating: FeedbackOut;
  /** What was rated, for the button's accessible name ("Undo your rating of this answer"). */
  what: string;
  onUndone: (restored: string | null) => void;
}) {
  const [open, setOpen] = useState(() => canUndoRating(rating));
  const until = rating.undo_until;
  useEffect(() => {
    if (!until) return;
    const left = new Date(until).getTime() - Date.now();
    if (left > MAX_TIMEOUT_MS) return; // a timer that long would fire at once
    const timer = setTimeout(() => setOpen(false), Math.max(0, left));
    return () => clearTimeout(timer);
  }, [until]);
  const undo = useMutation({
    mutationFn: () => undoFeedback(rating.id),
    onSuccess: (out) => {
      const restored = out.result["restored"];
      onUndone(typeof restored === "string" ? restored : null);
    },
  });

  return (
    <>
      {open ? (
        <Button
          size="sm"
          variant="link"
          className="h-auto px-1 py-0"
          aria-label={`Undo your rating of ${what}`}
          disabled={undo.isPending}
          onClick={() => undo.mutate()}
        >
          Undo
        </Button>
      ) : null}
      {undo.isError ? (
        <span role="alert" className="text-destructive">
          {describeError(undo.error)}
        </span>
      ) : null}
    </>
  );
}
