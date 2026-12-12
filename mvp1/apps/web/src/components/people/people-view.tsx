"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useId, useState } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { queryKeys } from "@/lib/api";
import { fetchPeople, fetchReview } from "@/lib/people";

/** People (MVP2 1): everyone your sources name, merged across sources only when the evidence
 * says so. Each person's page shows only cited aliases, attributes and relationships. */
export function PeopleView() {
  const searchId = useId();
  const [q, setQ] = useState("");
  const people = useQuery({ queryKey: queryKeys.people(q), queryFn: () => fetchPeople(q.trim() || undefined) });
  const review = useQuery({ queryKey: queryKeys.identityReview, queryFn: fetchReview });
  const waiting = review.data?.length ?? 0;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">People</h1>
        <p className="text-sm text-muted-foreground">
          The people named in your calendar, email, Drive files and documents. Two mentions become one person only when
          they share an email address or you say they are the same. You can undo any merge.
        </p>
      </div>
      {waiting > 0 ? (
        <section aria-labelledby="review-waiting" className="flex flex-wrap items-center gap-3 rounded-md border p-4">
          <h2 id="review-waiting" className="text-sm font-semibold">
            {waiting === 1 ? "1 possible duplicate to review" : `${waiting} possible duplicates to review`}
          </h2>
          <Link href="/people/review" className="text-sm underline underline-offset-4">
            Review them
          </Link>
        </section>
      ) : null}
      <div className="flex max-w-sm flex-col gap-1.5">
        <Label htmlFor={searchId}>Find a person</Label>
        <Input id={searchId} type="search" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder="Name or email address" />
      </div>
      {people.isPending ? <Pending label="Loading people" /> : null}
      {people.isError ? <PanelError error={people.error} onRetry={() => void people.refetch()} /> : null}
      {people.isSuccess && people.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {q ? "Nobody matches that." : "No people yet. They appear as your sources name them."}
        </p>
      ) : null}
      {people.isSuccess && people.data.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-md border" aria-label="People">
          {people.data.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-2 px-4 py-3">
              <Link href={`/people/${p.id}`} className="font-medium underline-offset-4 hover:underline">
                {p.display_name}
              </Link>
              {p.is_self ? <Badge>You</Badge> : null}
              {p.open_reviews > 0 ? <Badge tone="warning">Possible duplicate</Badge> : null}
              <span className="text-sm text-muted-foreground">
                {p.emails.length > 0 ? p.emails.join(", ") : "No email address known"}
                {p.merged_count > 0 ? ` · ${p.merged_count} merged in` : ""}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
