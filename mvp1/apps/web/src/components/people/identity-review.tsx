"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CircleHelp, Mail, Merge, Split, Users } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { SourceIcon } from "@/components/memory-ui/source";
import { PanelError } from "@/components/panel-state";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Kbd } from "@/components/ui/kbd";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { api, describeError, queryKeys, type ReviewItem, unwrap } from "@/lib/api";
import { fetchReview, groupByQuestion, namesText, type ReviewQuestion, reviewReasons, sourceText } from "@/lib/people";

type Choice = "same" | "different" | "not_sure";

const DONE_TEXT: Record<Choice, string> = {
  same: "Merged. You can unmerge them from the person's page.",
  different: "Kept as two people. You won't be asked about them again.",
  not_sure: "Kept as two people for now. You won't be asked again for 30 days.",
};

function Person({ person, label }: { person: NonNullable<ReviewItem["first"]>; label: string }) {
  return (
    <div className="flex flex-1 flex-col gap-3 rounded-lg border bg-card p-4 text-sm shadow-xs">
      <p className="text-caption font-semibold tracking-[0.08em] text-muted-foreground uppercase">{label}</p>
      <div className="flex items-center gap-3">
        <Avatar name={person.display_name} size="lg" className="size-11 text-sm" />
        <p className="text-h3">{person.display_name}</p>
      </div>
      {person.names.length > 1 ? <p>Also: {person.names.filter((n) => n !== person.display_name).join(", ")}</p> : null}
      <p className="flex items-center gap-1.5">
        <Mail aria-hidden className="size-4 shrink-0 text-muted-foreground" />
        {person.emails.length > 0 ? person.emails.join(", ") : "No email address known"}
      </p>
      <p className="flex flex-wrap items-center gap-1.5 text-muted-foreground">
        {person.source_types.map((t) => (
          <SourceIcon key={t} type={t} className="size-4" />
        ))}
        From {person.source_types.map(sourceText).join(", ")}
      </p>
      <Link href={`/people/${person.id}`} className="mt-auto w-fit text-small font-medium text-primary underline-offset-4 hover:underline">
        Open {person.display_name}
      </Link>
    </div>
  );
}

const KEYS: Record<string, Choice> = { m: "same", s: "different", n: "not_sure" };

function Pair({
  item,
  onAnswered,
  positionText,
  level,
  shortcuts,
}: {
  item: ReviewItem;
  onAnswered: (text: string) => void;
  positionText: string;
  /** A pair on its own is the question (h2); inside a question of several it is one part (h3). */
  level: 2 | 3;
  shortcuts: boolean;
}) {
  const queryClient = useQueryClient();
  const answer = useMutation({
    mutationFn: (decision: Choice) =>
      unwrap(
        api().POST("/api/v1/identity-review/{candidate_id}", {
          params: { path: { candidate_id: item.id } },
          body: { decision },
        }),
      ),
    onSuccess: (_row, decision) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.identityReview });
      void queryClient.invalidateQueries({ queryKey: ["people"] });
      void queryClient.invalidateQueries({ queryKey: queryKeys.notifications });
      onAnswered(DONE_TEXT[decision]);
    },
  });
  // M, S and N answer the first pair on the page; never while typing or with a modifier.
  const { mutate, isPending } = answer;
  useEffect(() => {
    if (!shortcuts) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.repeat || isPending) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true'], [role='dialog']")) return;
      const decision = KEYS[event.key.toLowerCase()];
      if (!decision) return;
      event.preventDefault();
      mutate(decision);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shortcuts, mutate, isPending]);
  if (!item.first || !item.second) return null;
  const titleId = `pair-${item.id}`;
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <li>
      <article aria-labelledby={titleId} className="flex flex-col gap-4 rounded-xl border bg-surface-sunken/60 p-4 sm:p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <Heading id={titleId} className="text-h3">
            Is {item.first.display_name} the same person as {item.second.display_name}?
          </Heading>
          <span className="text-caption text-muted-foreground tabular">{positionText}</span>
        </div>
        <div className="relative flex flex-col gap-3 sm:flex-row">
          <Person person={item.first} label="Seen more recently" />
          <span
            aria-hidden
            className="absolute top-1/2 left-1/2 hidden size-8 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border bg-card font-serif text-small font-semibold text-muted-foreground shadow-sm sm:flex"
          >
            ?
          </span>
          <Person person={item.second} label="Known before" />
        </div>
        <p className="flex items-start gap-2 text-sm">
          <CircleHelp aria-hidden className="mt-0.5 size-4 shrink-0 text-state-possible" />
          <span>Asked because {reviewReasons(item).join(", and ")}.</span>
        </p>
        <div role="group" aria-label={`Your answer for ${item.first.display_name}`} className="grid gap-2 sm:grid-cols-3">
          <Button size="lg" variant="primary" disabled={answer.isPending} onClick={() => answer.mutate("same")}
            aria-keyshortcuts={shortcuts ? "M" : undefined}>
            <Merge aria-hidden />
            Same person
            {shortcuts ? <Kbd aria-hidden className="ml-1 hidden bg-primary-foreground/15 text-primary-foreground sm:inline-flex">M</Kbd> : null}
          </Button>
          <Button size="lg" variant="outline" disabled={answer.isPending} onClick={() => answer.mutate("different")}
            aria-keyshortcuts={shortcuts ? "S" : undefined}>
            <Split aria-hidden />
            Different people
            {shortcuts ? <Kbd aria-hidden className="ml-1 hidden sm:inline-flex">S</Kbd> : null}
          </Button>
          <Button size="lg" variant="outline" disabled={answer.isPending} onClick={() => answer.mutate("not_sure")}
            aria-keyshortcuts={shortcuts ? "N" : undefined}>
            <CircleHelp aria-hidden />
            Not sure
            {shortcuts ? <Kbd aria-hidden className="ml-1 hidden sm:inline-flex">N</Kbd> : null}
          </Button>
        </div>
        {answer.isError ? <p role="alert" className="text-sm text-destructive">{describeError(answer.error)}</p> : null}
      </article>
    </li>
  );
}

/**
 * One question of several pairs (M3-22b): the pairs that join the same people, each answered as
 * on its own. The question stays until its last pair is answered, as its feed item does.
 */
function Question({
  question,
  position,
  total,
  onAnswered,
  shortcuts,
}: {
  question: ReviewQuestion;
  position: number;
  total: number;
  onAnswered: (text: string) => void;
  shortcuts: boolean;
}) {
  const titleId = `question-${question.id}`;
  const count = question.pairs.length;
  return (
    <li>
      <section aria-labelledby={titleId} className="flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-xs sm:p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id={titleId} className="flex items-center gap-2 text-h3">
            <Users aria-hidden className="size-4 shrink-0 text-state-possible" />
            Are any of {namesText(question.people)} the same person?
          </h2>
          <span className="text-caption text-muted-foreground tabular">
            {position} of {total}
          </span>
        </div>
        <p className="text-sm text-muted-foreground">
          These {count} pairs join the same people, so they are one question. Answer each pair; the question stays until its
          last pair is answered.
        </p>
        <ul className="flex flex-col gap-3" aria-label={`Pairs in this question, ${count}`}>
          {question.pairs.map((item, index) => (
            <Pair
              key={item.id}
              item={item}
              onAnswered={onAnswered}
              positionText={`Pair ${index + 1} of ${count}`}
              level={3}
              shortcuts={shortcuts && index === 0}
            />
          ))}
        </ul>
      </section>
    </li>
  );
}

/** Identity review (REQ-4.8-05): Same person, Different people or Not sure. Nothing is merged
 * on a name alone; these are the pairs the policy could not decide, one card per question. */
export function IdentityReview() {
  const review = useQuery({ queryKey: queryKeys.identityReview, queryFn: fetchReview });
  const [done, setDone] = useState<string | null>(null);
  const questions = groupByQuestion(review.data ?? []);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <Link href="/people" className="flex w-fit items-center gap-1 text-caption font-medium tracking-[0.08em] text-muted-foreground uppercase hover:text-foreground">
          <ArrowLeft aria-hidden className="size-3.5" />
          People
        </Link>
        <h1 className="text-h1">Review possible duplicates</h1>
        <p className="text-sm text-muted-foreground">
          These mentions might be one person. Only you decide: a shared name is never enough to merge them.
          &ldquo;Not sure&rdquo; keeps them apart and asks again in 30 days.
        </p>
      </div>
      <div aria-live="polite">{done ? <p role="status" className="text-sm">{done}</p> : null}</div>
      {review.isPending ? <Skeleton className="h-72 w-full" /> : null}
      {review.isError ? <PanelError error={review.error} onRetry={() => void review.refetch()} /> : null}
      {review.isSuccess && review.data.length === 0 ? (
        <EmptyState illustration="review" description="Nothing to review." />
      ) : null}
      {review.isSuccess && review.data.length > 0 ? (
        <ul className="flex flex-col gap-4" aria-label="Possible duplicates">
          {questions.map((question, index) =>
            question.pairs.length === 1 ? (
              <Pair
                key={question.id}
                item={question.pairs[0]!}
                onAnswered={setDone}
                positionText={`${index + 1} of ${questions.length}`}
                level={2}
                shortcuts={index === 0}
              />
            ) : (
              <Question
                key={question.id}
                question={question}
                position={index + 1}
                total={questions.length}
                onAnswered={setDone}
                shortcuts={index === 0}
              />
            ),
          )}
        </ul>
      ) : null}
    </div>
  );
}
