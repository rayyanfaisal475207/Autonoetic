"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Plus, Quote } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DueChip } from "@/components/goals/due-chip";
import { emptyFields, GoalDialog, type GoalFields } from "@/components/goals/goal-form";
import { PanelError } from "@/components/panel-state";
import { PlanMyWeekButton } from "@/components/plans/plan-my-week";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, describeError, unwrap } from "@/lib/api";
import {
  fetchGoals,
  fetchProposals,
  GOAL_STATUS,
  type GoalDetail,
  goalKeys,
  type GoalProposal,
  type GoalSummary,
  type GoalTab,
  goalTab,
} from "@/lib/goals";

/** A goal row: title, status, due date and milestone progress (wireframe §19a). */
function GoalRow({ row }: { row: GoalSummary }) {
  const g = row.goal;
  const status = GOAL_STATUS[g.status ?? "draft"];
  return (
    <li className="flex flex-col gap-1.5 px-4 py-3.5">
      <div className="flex flex-wrap items-center gap-2">
        <Link href={`/goals/${g.goal_id}`} className="font-medium text-foreground underline-offset-4 hover:underline">
          {g.title}
        </Link>
        <Badge tone={status.tone}>{status.text}</Badge>
        <span className="ml-auto">
          <DueChip due={g.target_date} overdue={row.overdue} />
        </span>
      </div>
      <p className="flex flex-wrap items-center gap-2 text-small text-muted-foreground">
        {row.milestones_total > 0
          ? `${row.milestones_done} of ${row.milestones_total} milestones done`
          : "No milestones yet"}
        {row.milestones_overdue > 0 ? (
          <Badge tone="bad">
            {row.milestones_overdue === 1 ? "1 milestone overdue" : `${row.milestones_overdue} milestones overdue`}
          </Badge>
        ) : null}
        {g.status === "draft" && !g.completion_condition ? <span>Add how you&apos;ll know it&apos;s done to confirm it.</span> : null}
      </p>
      {row.overdue || row.milestones_overdue > 0 ? (
        <Link href={`/goals/${g.goal_id}#check-in`} className="w-fit text-sm font-medium text-primary underline-offset-4 hover:underline">
          Check in on {g.title}
        </Link>
      ) : null}
    </li>
  );
}

/** A goal found in a source (REQ-4.13-02; SRS 4.13.2): its text and where it came from. It
 * becomes a draft only when the user takes it, and starts only after they confirm it. */
function ProposalRow({ proposal }: { proposal: GoalProposal }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const [reviewing, setReviewing] = useState(false);
  const accept = useMutation({
    mutationFn: (f: GoalFields) =>
      unwrap(
        api().POST("/api/v1/goals/proposals/{proposal_id}/accept", {
          params: { path: { proposal_id: proposal.proposal_id } },
          body: { title: f.title, target_date: f.target_date, completion_condition: f.completion_condition },
        }),
      ),
    onSuccess: (detail: GoalDetail) => {
      void queryClient.invalidateQueries({ queryKey: goalKeys.all });
      router.push(`/goals/${detail.goal.goal_id}`);
    },
  });
  const reject = useMutation({
    mutationFn: () =>
      unwrap(api().POST("/api/v1/goals/proposals/{proposal_id}/reject", { params: { path: { proposal_id: proposal.proposal_id } } })),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: goalKeys.proposals }),
  });
  return (
    <li className="flex flex-col gap-2 px-4 py-3.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{proposal.title}</span>
        <Badge tone="warning">Suggested</Badge>
        <span className="ml-auto">
          <DueChip due={proposal.target_date} />
        </span>
      </div>
      <p className="flex flex-wrap items-center gap-1.5 text-small text-muted-foreground">
        <FileText aria-hidden className="size-3.5" />
        Suggested from “{proposal.evidence.document_title}”, version {proposal.evidence.version_no}
      </p>
      <blockquote className="flex gap-2 border-l-2 border-evidence/40 pl-3 font-serif text-sm text-muted-foreground">
        <Quote aria-hidden className="size-3.5 shrink-0 text-evidence" />
        <span>{proposal.evidence.quote}</span>
      </blockquote>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="primary" onClick={() => setReviewing(true)}>
          Review and take it
        </Button>
        <Button size="sm" variant="ghost" disabled={reject.isPending} onClick={() => reject.mutate()}>
          Not a goal of mine
        </Button>
      </div>
      {reject.isError ? <p role="alert" className="text-sm text-destructive">{describeError(reject.error)}</p> : null}
      <GoalDialog
        open={reviewing}
        onOpenChange={setReviewing}
        title="Take this goal"
        description="It is saved as a draft. You confirm it and how you'll know it's done before it is planned."
        initial={emptyFields({ title: proposal.title, target_date: proposal.target_date })}
        submitLabel="Save as draft"
        pending={accept.isPending}
        error={accept.error}
        onSubmit={(f) => accept.mutate(f)}
      />
    </li>
  );
}

function GoalList({ rows, empty }: { rows: GoalSummary[]; empty: string }) {
  if (rows.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <Card className="overflow-hidden">
      <ul className="flex flex-col divide-y">
        {rows.map((r) => (
          <GoalRow key={r.goal.goal_id} row={r} />
        ))}
      </ul>
    </Card>
  );
}

/** The Goals screen (wireframe §19a; REQ-4.13-01, -02): active, waiting and closed goals,
 * goals suggested from sources, and a new goal, which starts as a draft. */
export function GoalsView() {
  const queryClient = useQueryClient();
  const goals = useQuery({ queryKey: goalKeys.list, queryFn: fetchGoals });
  const proposals = useQuery({ queryKey: goalKeys.proposals, queryFn: fetchProposals });
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<GoalDetail | null>(null);
  const [tab, setTab] = useState<GoalTab>("active");
  const create = useMutation({
    mutationFn: (f: GoalFields) => unwrap(api().POST("/api/v1/goals", { body: f })),
    onSuccess: (detail) => {
      void queryClient.invalidateQueries({ queryKey: goalKeys.all });
      setCreating(false);
      setTab("waiting");
      if (detail.goal.completion_condition) setCreated(detail);
    },
  });
  const confirm = useMutation({
    mutationFn: (detail: GoalDetail) =>
      unwrap(
        api().POST("/api/v1/goals/{goal_id}/confirm", {
          params: { path: { goal_id: detail.goal.goal_id }, header: { "if-match": `"${detail.goal.row_version ?? ""}"` } },
          body: { confirm_completion_condition: true },
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: goalKeys.all });
      setCreated(null);
      setTab("active");
    },
  });

  const rows = goals.data ?? [];
  const byTab = (t: GoalTab) => rows.filter((r) => goalTab(r.goal.status ?? "draft") === t);
  const waitingCount = byTab("waiting").length + (proposals.data?.length ?? 0);
  const nothing = goals.isSuccess && rows.length === 0 && proposals.isSuccess && proposals.data.length === 0;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Goals"
        description="Things you are working towards. A goal starts only after you confirm it and how you'll know it's done."
        actions={
          <>
            <PlanMyWeekButton variant="outline" />
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden />
              New goal
            </Button>
          </>
        }
      />
      {goals.isPending ? (
        <div className="flex flex-col gap-2" aria-hidden>
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      ) : null}
      {goals.isError ? <PanelError error={goals.error} onRetry={() => void goals.refetch()} title="Your goals couldn't load" /> : null}
      {nothing ? (
        <EmptyState
          title="No goals yet"
          description="Add one, or answer a few questions and review the drafts."
          action={
            <>
              <Button onClick={() => setCreating(true)}>New goal</Button>
              <Button asChild variant="outline">
                <Link href="/onboarding">Answer a few questions</Link>
              </Button>
            </>
          }
        />
      ) : null}
      {goals.isSuccess && !nothing ? (
        <Tabs value={tab} onValueChange={(v) => setTab(v as GoalTab)}>
          <TabsList aria-label="Goals by status">
            <TabsTrigger value="active">Active ({byTab("active").length})</TabsTrigger>
            <TabsTrigger value="waiting">Waiting for you ({waitingCount})</TabsTrigger>
            <TabsTrigger value="closed">Paused and closed ({byTab("closed").length})</TabsTrigger>
          </TabsList>
          <TabsContent value="active">
            <GoalList rows={byTab("active")} empty="No active goals. Confirm a draft to start one." />
          </TabsContent>
          <TabsContent value="waiting" className="flex flex-col gap-5">
            <GoalList rows={byTab("waiting")} empty="No drafts waiting for you." />
            <section aria-labelledby="proposals-title" className="flex flex-col gap-2">
              <h2 id="proposals-title" className="text-h3 font-semibold">
                Found in your sources
              </h2>
              {proposals.isPending ? <Skeleton className="h-16 w-full" /> : null}
              {proposals.isError ? (
                <PanelError error={proposals.error} onRetry={() => void proposals.refetch()} title="Suggested goals couldn't load" />
              ) : null}
              {proposals.isSuccess && proposals.data.length === 0 ? (
                <p className="text-sm text-muted-foreground">Nothing suggested from your sources.</p>
              ) : null}
              {proposals.isSuccess && proposals.data.length > 0 ? (
                <Card className="overflow-hidden">
                  <ul className="flex flex-col divide-y">
                    {proposals.data.map((p) => (
                      <ProposalRow key={p.proposal_id} proposal={p} />
                    ))}
                  </ul>
                </Card>
              ) : null}
            </section>
          </TabsContent>
          <TabsContent value="closed">
            <GoalList rows={byTab("closed")} empty="Nothing paused or closed." />
          </TabsContent>
        </Tabs>
      ) : null}

      <GoalDialog
        open={creating}
        onOpenChange={setCreating}
        title="New goal"
        description="It is saved as a draft until you confirm it."
        initial={emptyFields()}
        submitLabel="Save as draft"
        pending={create.isPending}
        error={create.error}
        onSubmit={(f) => create.mutate(f)}
      />
      <AlertDialog open={created !== null} onOpenChange={(open) => (open ? null : setCreated(null))}>
        <AlertDialogContent>
          <AlertDialogTitle>Start this goal?</AlertDialogTitle>
          <AlertDialogDescription>
            {created?.goal.title}. Done when: {created?.goal.completion_condition}
          </AlertDialogDescription>
          {confirm.isError ? <p role="alert" className="text-sm text-destructive">{describeError(confirm.error)}</p> : null}
          <AlertDialogFooter>
            <AlertDialogCancel>Not yet</AlertDialogCancel>
            <AlertDialogAction
              onClick={(event) => {
                event.preventDefault();
                if (created) confirm.mutate(created);
              }}
            >
              Confirm goal and completion condition
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      {created === null && confirm.isSuccess ? (
        <p role="status" className="sr-only">
          Goal confirmed.
        </p>
      ) : null}
    </div>
  );
}
