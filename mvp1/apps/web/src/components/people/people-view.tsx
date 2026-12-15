"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Mail, Search, Users } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";

import { PanelError } from "@/components/panel-state";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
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
      <PageHeader
        title="People"
        description="The people named in your calendar, email, Drive files and documents. Two mentions become one person only when they share an email address or you say they are the same. You can undo any merge."
      />
      {waiting > 0 ? (
        <section
          aria-labelledby="review-waiting"
          className="flex flex-wrap items-center gap-3 rounded-xl border border-state-possible/30 bg-state-possible-soft/60 px-4 py-3"
        >
          <span className="flex size-9 items-center justify-center rounded-full bg-card text-state-possible shadow-xs">
            <Users aria-hidden className="size-4" />
          </span>
          <h2 id="review-waiting" className="mr-auto text-sm font-semibold">
            {waiting === 1 ? "1 possible duplicate to review" : `${waiting} possible duplicates to review`}
          </h2>
          <Link href="/people/review" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Review them
            <ArrowRight aria-hidden />
          </Link>
        </section>
      ) : null}
      <div className="flex max-w-sm flex-col gap-1.5">
        <Label htmlFor={searchId} className="sr-only">
          Find a person
        </Label>
        <span className="relative">
          <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input id={searchId} type="search" value={q} onChange={(e) => setQ(e.target.value)}
            placeholder="Name or email address" className="pl-9" />
        </span>
      </div>
      {people.isPending ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" aria-hidden>
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
      ) : null}
      {people.isError ? <PanelError error={people.error} onRetry={() => void people.refetch()} /> : null}
      {people.isSuccess && people.data.length === 0 ? (
        q ? (
          <p className="text-sm text-muted-foreground">Nobody matches that.</p>
        ) : (
          <EmptyState illustration="people" description="No people yet. They appear as your sources name them." />
        )
      ) : null}
      {people.isSuccess && people.data.length > 0 ? (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" aria-label="People">
          {people.data.map((p) => (
            <li
              key={p.id}
              className="relative flex items-start gap-3 rounded-lg border bg-card p-4 shadow-xs transition-[box-shadow,transform,border-color] hover:-translate-y-px hover:border-primary/30 hover:shadow-md"
            >
              <Avatar name={p.display_name} size="lg" className="size-11 text-sm" />
              <div className="flex min-w-0 flex-1 flex-col gap-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Link href={`/people/${p.id}`} className="truncate font-medium text-foreground after:absolute after:inset-0 after:content-['']">
                    {p.display_name}
                  </Link>
                  {p.is_self ? <Badge tone="primary">You</Badge> : null}
                </div>
                <span className="flex min-w-0 items-center gap-1 text-small text-muted-foreground">
                  <Mail aria-hidden className="size-3.5 shrink-0" />
                  <span className="truncate">
                    {p.emails.length > 0 ? p.emails.join(", ") : "No email address known"}
                    {p.merged_count > 0 ? ` · ${p.merged_count} merged in` : ""}
                  </span>
                </span>
                {p.open_reviews > 0 ? (
                  <Badge tone="warning" className="w-fit">
                    Possible duplicate
                  </Badge>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
