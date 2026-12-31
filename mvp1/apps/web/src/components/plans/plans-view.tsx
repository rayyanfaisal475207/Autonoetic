"use client";

import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CalendarRange, GitCompareArrows, ListChecks, Scale, StickyNote } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PipelineSteps } from "@/components/memory-ui/pipeline-steps";
import { PanelError } from "@/components/panel-state";
import { usePlanMyWeek } from "@/components/plans/plan-my-week";
import { type EvidenceIndex, PlanCitations, SessionRow } from "@/components/plans/session-row";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DocumentSection } from "@/components/ui/document-section";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { api, describeError, unwrap } from "@/lib/api";
import { fetchGoal, type GoalDetail, goalKeys, type GoalEvidence, hoursText } from "@/lib/goals";
import { formatWhen } from "@/lib/memory";
import {
  currentPlan,
  fetchPlans,
  isOpen,
  type Plan,
  planKeys,
  type PlanRun,
  PLAN_STATUS,
  RESOLUTION_TEXT,
  runText,
  sessionsByDay,
  slotText,
  TRIGGER_TEXT,
  undecided,
} from "@/lib/plans";

const STEPS = ["Reading your goals", "Checking free time", "Placing sessions"] as const;

function horizonText(plan: Plan): string {
  const [from, to] = plan.plan.horizon;
  if (!from || !to) return "";
  const f = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" });
  return `${f.format(new Date(from))} – ${f.format(new Date(to))}`;
}

/** Why the runner-up lost, from the engine's recorded differences only (REQ-4.13-08). */
function WhyNot({ plan }: { plan: Plan }) {
  const [open, setOpen] = useState(false);
  const why = useQuery({
    queryKey: planKeys.whyNot(plan.plan.proposal_id),
    queryFn: () => unwrap(api().GET("/api/v1/plans/{plan_id}/why-not", { params: { path: { plan_id: plan.plan.proposal_id } } })),
    enabled: open,
  });
  return (
    <details className="text-sm" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="w-fit cursor-pointer font-medium text-primary">Why not this one?</summary>
      <div className="mt-2 flex flex-col gap-2">
        {why.isPending && open ? <Skeleton className="h-10 w-full" /> : null}
        {why.isError ? <PanelError error={why.error} onRetry={() => void why.refetch()} title="The comparison couldn't load" /> : null}
        {why.isSuccess ? (
          <>
            {why.data.differences.filter((d) => d.sentence).length > 0 ? (
              <ul className="flex list-disc flex-col gap-1 pl-5">
                {why.data.differences
                  .filter((d) => d.sentence)
                  .map((d) => (
                    <li key={d.factor}>{d.sentence}</li>
                  ))}
              </ul>
            ) : (
              <p className="text-muted-foreground">The two plans scored the same on every recorded factor.</p>
            )}
            {why.data.only_in_runner_up.length > 0 ? (
              <p className="text-muted-foreground">
                Only in the other plan: {why.data.only_in_runner_up.map((s) => slotText(s.start, s.end)).join("; ")}.
              </p>
            ) : null}
          </>
        ) : null}
      </div>
    </details>
  );
}

function PlanDocument({ plan, goals, evidence }: { plan: Plan; goals: ReadonlyMap<string, GoalDetail>; evidence: EvidenceIndex }) {
  const queryClient = useQueryClient();
  const p = plan.plan;
  const open = isOpen(plan);
  const sessions = p.sessions ?? [];
  const details = new Map(plan.details.map((d) => [d.session_id, d]));
  const waiting = undecided(plan);
  const goalTitle = (id: string) => goals.get(id)?.goal.title ?? "A goal";
  const milestoneTitle = (goalId: string, id: string) =>
    goals.get(goalId)?.milestones.find((m) => m.milestone.milestone_id === id)?.milestone.title ?? "A milestone";
  const all = useMutation({
    mutationFn: async (action: "accept" | "reject") => {
      let last: Plan | undefined;
      for (const s of waiting) {
        const path = { plan_id: p.proposal_id, plan_session_id: s.session_id };
        last = await unwrap(
          action === "accept"
            ? api().POST("/api/v1/plans/{plan_id}/sessions/{plan_session_id}/accept", { params: { path }, body: null })
            : api().POST("/api/v1/plans/{plan_id}/sessions/{plan_session_id}/reject", { params: { path } }),
        );
      }
      return last;
    },
    onSettled: () => void queryClient.invalidateQueries({ queryKey: planKeys.list }),
  });
  const competing = (p.conflicts ?? []).filter((c) => c.kind === "goal_competition");
  const overlaps = (p.conflicts ?? []).filter((c) => c.kind === "session_overlap");

  return (
    <Card className="flex flex-col gap-5 p-6">
      <DocumentSection title="Proposed sessions" icon={ListChecks}>
        {sessions.length === 0 ? (
          <p className="text-sm text-muted-foreground">No sessions could be placed this week.</p>
        ) : (
          <div className="flex flex-col gap-3">
            {sessionsByDay(sessions).map((day) => (
              <section key={day.key} aria-label={day.label} className="flex flex-col">
                <h3 className="text-caption font-semibold tracking-[0.08em] text-muted-foreground uppercase">{day.label}</h3>
                <ul className="flex flex-col divide-y">
                  {day.sessions.map((s) => (
                    <SessionRow key={s.session_id} plan={plan} session={s} detail={details.get(s.session_id)} evidence={evidence} open={open} />
                  ))}
                </ul>
              </section>
            ))}
            {open && waiting.length > 1 ? (
              <div className="flex flex-wrap gap-2 border-t pt-3">
                <Button size="sm" variant="primary" disabled={all.isPending} loading={all.isPending} onClick={() => all.mutate("accept")}>
                  Accept all {waiting.length}
                </Button>
                <Button size="sm" variant="ghost" disabled={all.isPending} onClick={() => all.mutate("reject")}>
                  Reject all
                </Button>
              </div>
            ) : null}
            {all.isError ? <p role="alert" className="text-sm text-destructive">{describeError(all.error)}</p> : null}
          </div>
        )}
      </DocumentSection>

      {(p.infeasible ?? []).length > 0 ? (
        <DocumentSection title="Can't fit" icon={AlertTriangle} tone="warning">
          <ul className="flex flex-col gap-3">
            {(p.infeasible ?? []).map((item) => (
              <li key={item.milestone_id} className="flex flex-col gap-2 rounded-lg border border-state-possible/30 bg-state-possible-soft/50 p-3">
                <p className="text-sm">
                  “{milestoneTitle(item.goal_id, item.milestone_id)}” ({goalTitle(item.goal_id)}) needs {hoursText(item.shortfall_hours)} more
                  than you have free before its date.{" "}
                  <PlanCitations evidenceIds={item.evidence_ids ?? []} evidence={evidence} label={milestoneTitle(item.goal_id, item.milestone_id)} />
                </p>
                <div className="flex flex-wrap gap-2">
                  {item.options.map((o) => (
                    <Button key={o} asChild size="sm" variant="outline">
                      <Link href={`/goals/${item.goal_id}`}>{RESOLUTION_TEXT[o]}</Link>
                    </Button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </DocumentSection>
      ) : null}

      {competing.length > 0 || overlaps.length > 0 ? (
        <DocumentSection title="Goals competing for time" icon={GitCompareArrows}>
          <ul className="flex flex-col gap-3">
            {[...competing, ...overlaps].map((c, i) => (
              <li key={`${c.kind}-${i}`} className="flex flex-col gap-2 rounded-lg border p-3">
                <p className="text-sm font-medium">{c.goal_ids.map(goalTitle).join(" and ")}</p>
                <p className="text-sm">
                  {c.kind === "goal_competition"
                    ? `Together they need ${c.shortfall_hours ? `${hoursText(c.shortfall_hours)} more` : "more time"} than you have free before the earlier due date.`
                    : "A session overlaps something in your calendar."}{" "}
                  <PlanCitations evidenceIds={c.evidence_ids} evidence={evidence} label={c.goal_ids.map(goalTitle).join(" and ")} />
                </p>
                <p className="text-sm text-muted-foreground">Suggested: {RESOLUTION_TEXT[c.suggested_resolution].toLowerCase()}.</p>
                <div className="flex flex-wrap gap-2">
                  {c.goal_ids.map((g) => (
                    <Button key={g} asChild size="sm" variant="outline">
                      <Link href={`/goals/${g}`}>Open {goalTitle(g)}</Link>
                    </Button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </DocumentSection>
      ) : null}

      {p.runner_up ? (
        <DocumentSection title="Other plan" icon={Scale}>
          <p className="text-sm">{p.runner_up.summary}</p>
          <WhyNot plan={plan} />
        </DocumentSection>
      ) : null}

      {(p.assumptions ?? []).length > 0 ? (
        <DocumentSection title="Assumptions" icon={StickyNote}>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">
            {(p.assumptions ?? []).map((a, i) => (
              <li key={i}>{a.text}</li>
            ))}
          </ul>
        </DocumentSection>
      ) : null}
    </Card>
  );
}

/** The Plans screen (wireframe §20, SDS Figure 24; REQ-4.13-05 to -11, -15, -17): a plan is a
 * document like the brief. Nothing is scheduled until the user accepts a session. */
export function PlansView() {
  const queryClient = useQueryClient();
  const plans = useQuery({ queryKey: planKeys.list, queryFn: fetchPlans });
  const [run, setRun] = useState<PlanRun | null>(null);
  const planMyWeek = usePlanMyWeek(setRun);
  const plan = plans.data ? currentPlan(plans.data) : null;
  // The goals the plan considers: their titles, milestones and the quotes their evidence holds.
  const goalQueries = useQueries({
    queries: (plan?.plan.goals_considered ?? []).map((id) => ({ queryKey: goalKeys.detail(id), queryFn: () => fetchGoal(id) })),
  });
  const goals = new Map<string, GoalDetail>();
  const evidence = new Map<string, GoalEvidence>();
  for (const q of goalQueries) {
    if (!q.data) continue;
    goals.set(q.data.goal.goal_id, q.data);
    for (const e of q.data.evidence) evidence.set(e.evidence_id, e);
  }
  const lastRun = run ?? queryClient.getQueryData<PlanRun>(planKeys.lastRun) ?? null;
  const noGoals = lastRun?.termination_reason === "NO_ACTIVE_GOAL";
  const status = plan ? PLAN_STATUS[plan.plan.status ?? "proposed"] : null;
  const expired = plan && (plan.plan.status ?? "proposed") === "proposed" && !isOpen(plan);

  return (
    <div className="mx-auto flex w-full max-w-[760px] flex-col gap-6">
      <PageHeader
        title={
          <span className="inline-flex flex-wrap items-center gap-3">
            {plan ? `Plan · ${horizonText(plan)}` : "Plans"}
            {status ? (
              <Badge tone={status.tone} shape="pill">
                {expired ? "Expired" : status.text}
              </Badge>
            ) : null}
          </span>
        }
        description={
          plan
            ? `Made ${formatWhen(plan.plan.generated_at)} · ${TRIGGER_TEXT[plan.plan.trigger]}. Nothing is scheduled until you accept it.`
            : "Sessions for your goals, placed in your free time. Nothing is scheduled until you accept it."
        }
        actions={
          <Button variant="primary" loading={planMyWeek.isPending} disabled={planMyWeek.isPending} onClick={() => planMyWeek.mutate()}>
            <CalendarRange aria-hidden />
            Plan my week
          </Button>
        }
      />
      {planMyWeek.isPending ? (
        <div role="status" aria-live="polite" className="flex flex-col gap-2 rounded-lg border bg-card p-4">
          <p className="text-sm">Planning your week…</p>
          <PipelineSteps steps={STEPS} current={1} label="Planning steps" />
        </div>
      ) : null}
      {planMyWeek.isError ? <PanelError error={planMyWeek.error} onRetry={() => planMyWeek.mutate()} title="Planning didn't finish" /> : null}
      {lastRun && runText(lastRun) && !noGoals ? (
        <p role="status" className="text-sm">
          {runText(lastRun)}
        </p>
      ) : null}
      {noGoals ? (
        <EmptyState
          compact
          title="Add and confirm a goal first"
          description="Plans are made only for active goals."
          action={
            <Button asChild>
              <Link href="/goals">Go to Goals</Link>
            </Button>
          }
        />
      ) : null}

      {plans.isPending ? (
        <div className="flex flex-col gap-2" aria-hidden>
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      ) : null}
      {plans.isError ? <PanelError error={plans.error} onRetry={() => void plans.refetch()} title="Your plans couldn't load" /> : null}
      {plans.isSuccess && !plan && !noGoals ? (
        <EmptyState
          title="No plan yet"
          description="Plan my week places sessions for your active goals in your free time."
          action={
            <Button onClick={() => planMyWeek.mutate()} disabled={planMyWeek.isPending}>
              Plan my week
            </Button>
          }
        />
      ) : null}
      {plan ? (
        <>
          {expired ? (
            <Alert variant="warning">
              <AlertTitle>This plan expired</AlertTitle>
              <AlertDescription>It was not decided in time. Plan your week again for current free time.</AlertDescription>
            </Alert>
          ) : null}
          {plan.plan.status === "superseded" ? (
            <Alert variant="warning">
              <AlertTitle>This plan is out of date</AlertTitle>
              <AlertDescription>Something it rests on changed. Plan your week again.</AlertDescription>
            </Alert>
          ) : null}
          {isOpen(plan) ? (
            <p className="text-small text-muted-foreground">Decide by {formatWhen(plan.expires_at)}; after that, ask for a new plan.</p>
          ) : null}
          {goalQueries.some((q) => q.isError) ? (
            <PanelError
              error={goalQueries.find((q) => q.isError)?.error}
              onRetry={() => goalQueries.forEach((q) => q.isError && void q.refetch())}
              title="Some goal details couldn't load"
            />
          ) : null}
          <PlanDocument plan={plan} goals={goals} evidence={evidence} />
        </>
      ) : null}
    </div>
  );
}
