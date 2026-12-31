"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ChevronDown, FileText, Pencil, Quote } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { CheckInCard, checkInReason } from "@/components/goals/checkpoint-card";
import { DueChip } from "@/components/goals/due-chip";
import { emptyFields, GoalDialog, type GoalFields } from "@/components/goals/goal-form";
import { Milestones } from "@/components/goals/milestones";
import { ChangeDiff } from "@/components/memory-ui/change-diff";
import { TimeRail } from "@/components/memory-ui/time-rail";
import { PanelError, Pending } from "@/components/panel-state";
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
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { PageHeader } from "@/components/ui/page-header";
import { StatTile } from "@/components/ui/stat-tile";
import { api, describeError, unwrap } from "@/lib/api";
import {
  ACTOR_TEXT,
  fetchCheckpoints,
  fetchGoal,
  GOAL_STATUS,
  type GoalDetail as Detail,
  goalKeys,
  type GoalStatus,
  historyText,
  hoursNeeded,
  hoursText,
  STATUS_CONFIRM,
  statusActions,
} from "@/lib/goals";
import { formatWhen } from "@/lib/memory";
import { planKeys } from "@/lib/plans";

function useGoalWrite(goalId: string) {
  const queryClient = useQueryClient();
  return (detail: Detail) => {
    queryClient.setQueryData(goalKeys.detail(goalId), detail);
    void queryClient.invalidateQueries({ queryKey: goalKeys.list });
    void queryClient.invalidateQueries({ queryKey: planKeys.all });
  };
}

function History({ detail }: { detail: Detail }) {
  if (detail.history.length === 0) return null;
  return (
    <section aria-labelledby="history-title" className="flex flex-col gap-3 rounded-lg border bg-card p-5 shadow-xs">
      <h2 id="history-title" className="text-h3 font-semibold">
        History
      </h2>
      <TimeRail
        label={`History of ${detail.goal.title}`}
        items={detail.history.map((h) => {
          const t = historyText(h);
          return {
            id: h.id,
            value: t.title,
            state: "earlier" as const,
            badge: <span className="text-caption text-muted-foreground">{ACTOR_TEXT[h.actor]}</span>,
            when: formatWhen(h.at),
            meta: t.before || t.after ? <ChangeDiff earlier={t.before ?? "none"} current={t.after ?? "none"} /> : null,
          };
        })}
      />
    </section>
  );
}

function Sources({ detail }: { detail: Detail }) {
  if (detail.evidence.length === 0) return null;
  return (
    <section aria-labelledby="sources-title" className="flex flex-col gap-2 rounded-lg border bg-card p-4 shadow-xs">
      <h2 id="sources-title" className="text-sm font-semibold">
        Where this goal came from
      </h2>
      <ul className="flex flex-col gap-3">
        {detail.evidence.map((e) => (
          <li key={e.evidence_id} className="flex flex-col gap-1">
            <span className="flex items-center gap-1.5 text-small text-muted-foreground">
              <FileText aria-hidden className="size-3.5" />
              {e.document_title}, version {e.version_no}
            </span>
            <blockquote className="flex gap-2 border-l-2 border-evidence/40 pl-3 font-serif text-sm">
              <Quote aria-hidden className="size-3.5 shrink-0 text-evidence" />
              <span>{e.quote}</span>
            </blockquote>
          </li>
        ))}
      </ul>
      <p className="text-small text-muted-foreground">
        Deleting this source also deletes the goal while it is still in the source&apos;s words and nothing else supports it.
        Edit its title to make it your own.
      </p>
    </section>
  );
}

/** Goal detail (wireframe §19b; REQ-4.13-01 to -03, -12 to -14): the goal and its completion
 * condition, milestones on a time rail, its sources, history, and the check-in when a date
 * has passed. Only the user changes a status. */
export function GoalDetail({ goalId }: { goalId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const written = useGoalWrite(goalId);
  const goal = useQuery({ queryKey: goalKeys.detail(goalId), queryFn: () => fetchGoal(goalId), retry: false });
  const checkpoints = useQuery({ queryKey: goalKeys.checkpoints(goalId), queryFn: () => fetchCheckpoints(goalId) });
  const [editing, setEditing] = useState(false);
  const [changing, setChanging] = useState<GoalStatus | null>(null);
  const [discarding, setDiscarding] = useState(false);
  const ifMatch = () => ({ "if-match": `"${goal.data?.goal.row_version ?? ""}"` });

  const edit = useMutation({
    mutationFn: (f: GoalFields) =>
      unwrap(api().PUT("/api/v1/goals/{goal_id}", { params: { path: { goal_id: goalId }, header: ifMatch() }, body: f })),
    onSuccess: (d) => {
      written(d);
      setEditing(false);
    },
  });
  const confirm = useMutation({
    mutationFn: () =>
      unwrap(
        api().POST("/api/v1/goals/{goal_id}/confirm", {
          params: { path: { goal_id: goalId }, header: ifMatch() },
          body: { confirm_completion_condition: true },
        }),
      ),
    onSuccess: written,
  });
  const status = useMutation({
    mutationFn: (to: GoalStatus) =>
      unwrap(api().POST("/api/v1/goals/{goal_id}/status", { params: { path: { goal_id: goalId }, header: ifMatch() }, body: { status: to } })),
    onSuccess: (d) => {
      written(d);
      setChanging(null);
    },
  });
  const discard = useMutation({
    mutationFn: () => unwrap(api().DELETE("/api/v1/goals/{goal_id}", { params: { path: { goal_id: goalId }, header: ifMatch() } })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: goalKeys.all });
      router.push("/goals");
    },
  });

  const back = (
    <Link href="/goals" className="inline-flex items-center gap-1 normal-case tracking-normal text-primary underline-offset-4 hover:underline">
      <ArrowLeft aria-hidden className="size-3.5" />
      Goals
    </Link>
  );
  if (goal.isPending) return <Pending label="Loading the goal" />;
  if (goal.isError) {
    return (
      <div className="flex flex-col gap-4">
        <div className="text-caption font-medium uppercase">{back}</div>
        <PanelError error={goal.error} onRetry={() => void goal.refetch()} title="This goal couldn't load" />
      </div>
    );
  }
  const d = goal.data;
  const g = d.goal;
  const st = g.status ?? "draft";
  const actions = statusActions(st);
  const waiting = st === "draft" || st === "changed";
  const reason = ["active", "changed"].includes(st) ? checkInReason(d) : null;
  const needed = hoursNeeded(d.milestones);
  const pendingCheckpoints = (checkpoints.data ?? []).filter((c) => !c.checkpoint.milestone_id);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={back}
        title={
          <span className="inline-flex flex-wrap items-center gap-3">
            {g.title}
            <Badge tone={GOAL_STATUS[st].tone}>{GOAL_STATUS[st].text}</Badge>
          </span>
        }
        description={
          <span className="flex flex-wrap items-center gap-2">
            <span>Done when: {g.completion_condition ?? "not set yet"}</span>
            <DueChip due={g.target_date} overdue={d.overdue} />
          </span>
        }
        actions={
          <>
            <Button variant="outline" onClick={() => setEditing(true)}>
              <Pencil aria-hidden />
              Edit
            </Button>
            {actions.length > 0 ? (
              // Not modal: a dialog opened from a modal menu item leaves the page inert after it closes.
              <DropdownMenu modal={false}>
                <DropdownMenuTrigger asChild>
                  <Button variant="outline">
                    Status
                    <ChevronDown aria-hidden />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  {actions.map((a) => (
                    <DropdownMenuItem key={a.to} onSelect={() => setChanging(a.to)} className={a.destructive ? "text-destructive" : undefined}>
                      {a.label}
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            ) : null}
          </>
        }
      />

      {waiting ? (
        <section aria-labelledby="confirm-title" className="flex flex-col gap-2 rounded-lg border border-state-possible/30 bg-state-possible-soft p-4">
          <h2 id="confirm-title" className="font-semibold">
            {st === "changed" ? "Confirm this goal again" : "Start this goal?"}
          </h2>
          <p className="text-sm">
            {g.completion_condition
              ? `It is planned only after you confirm it and how you'll know it's done: ${g.completion_condition}`
              : "Add how you'll know it's done (Edit), then confirm it. Until then it is not planned."}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="primary" disabled={!g.completion_condition || confirm.isPending} loading={confirm.isPending}
              onClick={() => confirm.mutate()}>
              Confirm goal and completion condition
            </Button>
            {st === "draft" ? (
              <Button size="sm" variant="ghost" onClick={() => setDiscarding(true)}>
                Discard draft
              </Button>
            ) : null}
          </div>
          {confirm.isError ? <p role="alert" className="text-sm text-destructive">{describeError(confirm.error)}</p> : null}
        </section>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="flex min-w-0 flex-col gap-6">
          {checkpoints.isError ? (
            <PanelError error={checkpoints.error} onRetry={() => void checkpoints.refetch()} title="Progress questions couldn't load" />
          ) : null}
          <Milestones detail={d} checkpoints={checkpoints.data ?? []} />
          <History detail={d} />
        </div>
        <aside aria-label="About this goal" className="flex flex-col gap-4">
          {reason ? (
            <div id="check-in">
              <CheckInCard detail={d} reason={reason} />
            </div>
          ) : null}
          {pendingCheckpoints.length > 0 ? (
            <p className="text-sm text-muted-foreground">
              {pendingCheckpoints.length} progress question{pendingCheckpoints.length === 1 ? "" : "s"} waiting in{" "}
              <Link href="/insights" className="text-primary underline-offset-4 hover:underline">
                Insights
              </Link>
              .
            </p>
          ) : null}
          <StatTile label="Hours of open work" value={hoursText(needed)} detail="From the estimates of open milestones" />
          {st === "active" ? (
            <div className="flex flex-col gap-2 rounded-lg border bg-card p-4 shadow-xs">
              <p className="text-sm font-semibold">This goal</p>
              <PlanMyWeekButton variant="outline" />
            </div>
          ) : null}
          <Sources detail={d} />
        </aside>
      </div>

      <GoalDialog
        open={editing}
        onOpenChange={setEditing}
        title="Edit goal"
        description={st === "active" ? "Changing how you'll know it's done takes the goal out of planning until you confirm it again." : undefined}
        initial={emptyFields(g)}
        submitLabel="Save"
        pending={edit.isPending}
        error={edit.error}
        onSubmit={(f) => edit.mutate(f)}
      />
      <AlertDialog open={changing !== null} onOpenChange={(open) => (open ? null : setChanging(null))}>
        <AlertDialogContent>
          <AlertDialogTitle>{changing ? STATUS_CONFIRM[changing]?.title : ""}</AlertDialogTitle>
          <AlertDialogDescription>{changing ? STATUS_CONFIRM[changing]?.text : ""}</AlertDialogDescription>
          {status.isError ? <p role="alert" className="text-sm text-destructive">{describeError(status.error)}</p> : null}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              destructive={changing === "abandoned"}
              onClick={(event) => {
                event.preventDefault();
                if (changing) status.mutate(changing);
              }}
            >
              {actions.find((a) => a.to === changing)?.label ?? "Change"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <AlertDialog open={discarding} onOpenChange={setDiscarding}>
        <AlertDialogContent>
          <AlertDialogTitle>Discard this draft?</AlertDialogTitle>
          <AlertDialogDescription>“{g.title}” was never started. It is removed with its milestones.</AlertDialogDescription>
          {discard.isError ? <p role="alert" className="text-sm text-destructive">{describeError(discard.error)}</p> : null}
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction
              destructive
              onClick={(event) => {
                event.preventDefault();
                discard.mutate();
              }}
            >
              Discard draft
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
