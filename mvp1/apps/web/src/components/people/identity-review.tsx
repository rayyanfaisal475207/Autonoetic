"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Button } from "@/components/ui/button";
import { api, describeError, queryKeys, type ReviewItem, unwrap } from "@/lib/api";
import { fetchReview, reviewReasons, sourceText } from "@/lib/people";

type Choice = "same" | "different" | "not_sure";

const DONE_TEXT: Record<Choice, string> = {
  same: "Merged. You can unmerge them from the person's page.",
  different: "Kept as two people. You won't be asked about them again.",
  not_sure: "Kept as two people for now. You won't be asked again for 30 days.",
};

function Person({ person, label }: { person: NonNullable<ReviewItem["first"]>; label: string }) {
  return (
    <div className="flex flex-1 flex-col gap-1 rounded-md border p-3 text-sm">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="font-medium">{person.display_name}</p>
      {person.names.length > 1 ? <p>Also: {person.names.filter((n) => n !== person.display_name).join(", ")}</p> : null}
      <p>{person.emails.length > 0 ? person.emails.join(", ") : "No email address known"}</p>
      <p className="text-muted-foreground">From {person.source_types.map(sourceText).join(", ")}</p>
      <Link href={`/people/${person.id}`} className="w-fit underline underline-offset-4">
        Open {person.display_name}
      </Link>
    </div>
  );
}

function Pair({ item, onAnswered }: { item: ReviewItem; onAnswered: (text: string) => void }) {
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
  if (!item.first || !item.second) return null;
  const titleId = `pair-${item.id}`;
  return (
    <li>
      <article aria-labelledby={titleId} className="flex flex-col gap-3 rounded-md border p-4">
        <h2 id={titleId} className="text-base font-semibold">
          Is {item.first.display_name} the same person as {item.second.display_name}?
        </h2>
        <div className="flex flex-col gap-3 sm:flex-row">
          <Person person={item.first} label="Seen more recently" />
          <Person person={item.second} label="Known before" />
        </div>
        <p className="text-sm">Asked because {reviewReasons(item).join(", and ")}.</p>
        <div role="group" aria-label={`Your answer for ${item.first.display_name}`} className="flex flex-wrap gap-2">
          <Button size="sm" disabled={answer.isPending} onClick={() => answer.mutate("same")}>
            Same person
          </Button>
          <Button size="sm" variant="outline" disabled={answer.isPending} onClick={() => answer.mutate("different")}>
            Different people
          </Button>
          <Button size="sm" variant="outline" disabled={answer.isPending} onClick={() => answer.mutate("not_sure")}>
            Not sure
          </Button>
        </div>
        {answer.isError ? <p role="alert" className="text-sm text-destructive">{describeError(answer.error)}</p> : null}
      </article>
    </li>
  );
}

/** Identity review (REQ-4.8-05): Same person, Different people or Not sure. Nothing is merged
 * on a name alone; these are the pairs the policy could not decide. */
export function IdentityReview() {
  const review = useQuery({ queryKey: queryKeys.identityReview, queryFn: fetchReview });
  const [done, setDone] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <Link href="/people" className="w-fit text-sm underline underline-offset-4">People</Link>
        <h1 className="text-2xl font-semibold tracking-tight">Review possible duplicates</h1>
        <p className="text-sm text-muted-foreground">
          These mentions might be one person. Only you decide: a shared name is never enough to merge them.
          &ldquo;Not sure&rdquo; keeps them apart and asks again in 30 days.
        </p>
      </div>
      <div aria-live="polite">{done ? <p role="status" className="text-sm">{done}</p> : null}</div>
      {review.isPending ? <Pending label="Loading the review" /> : null}
      {review.isError ? <PanelError error={review.error} onRetry={() => void review.refetch()} /> : null}
      {review.isSuccess && review.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing to review.</p>
      ) : null}
      {review.isSuccess && review.data.length > 0 ? (
        <ul className="flex flex-col gap-4" aria-label="Possible duplicates">
          {review.data.map((item) => (
            <Pair key={item.id} item={item} onAnswered={setDone} />
          ))}
        </ul>
      ) : null}
    </div>
  );
}
