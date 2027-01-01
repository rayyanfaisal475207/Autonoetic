"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useId, useState, type FormEvent } from "react";

import { CheckpointCard } from "@/components/goals/checkpoint-card";
import { DueChip } from "@/components/ui/due-chip";
import type { MemoryState } from "@/components/memory-ui/state-badge";
import { TimeRail, type TimeRailItem } from "@/components/memory-ui/time-rail";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api, describeError, unwrap } from "@/lib/api";
import {
  type CheckpointRow,
  type GoalDetail,
  goalKeys,
  hoursText,
  type Milestone,
  MILESTONE_STATUS,
  type MilestoneRow,
  type RejectedMilestone,
} from "@/lib/goals";
import { planKeys } from "@/lib/plans";

interface MilestoneFields {
  title: string;
  due: string;
  estimate: string;
  completion_condition: string;
}

function fieldsOf(m?: Milestone): MilestoneFields {
  return {
    title: m?.title ?? "",
    due: m?.due ? m.due.slice(0, 10) : "",
    estimate: m?.estimate_hours != null ? String(m.estimate_hours) : "",
    completion_condition: m?.completion_condition ?? "",
  };
}

function MilestoneForm({
  initial,
  submitLabel,
  pending,
  error,
  onSubmit,
  onCancel,
}: {
  initial: MilestoneFields;
  submitLabel: string;
  pending: boolean;
  error: unknown;
  onSubmit: (f: MilestoneFields) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const [f, setF] = useState(initial);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit({ ...f, title: f.title.trim(), completion_condition: f.completion_condition.trim() });
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`${id}-title`}>Milestone</Label>
        <Input id={`${id}-title`} required maxLength={200} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
      </div>
      <div className="flex flex-wrap gap-4">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-due`}>Due date</Label>
          <Input id={`${id}-due`} type="date" className="w-44" value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-estimate`}>Estimate (hours)</Label>
          <Input id={`${id}-estimate`} type="number" inputMode="decimal" min={0.25} step={0.25} className="w-32" value={f.estimate}
            onChange={(e) => setF({ ...f, estimate: e.target.value })} />
        </div>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`${id}-done`}>Done when</Label>
        <Textarea id={`${id}-done`} rows={2} maxLength={500} value={f.completion_condition}
          onChange={(e) => setF({ ...f, completion_condition: e.target.value })} />
      </div>
      {error ? <p role="alert" className="text-sm text-destructive">{describeError(error)}</p> : null}
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" loading={pending} disabled={pending || !f.title}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}

const toBody = (f: MilestoneFields) => ({
  title: f.title,
  due: f.due || null,
  estimate_hours: f.estimate ? Number(f.estimate) : null,
  completion_condition: f.completion_condition || null,
});

function railState(row: MilestoneRow, next: boolean): MemoryState {
  const status = row.milestone.status ?? "planned";
  if (status === "proposed") return "possible";
  if (row.overdue) return "conflict";
  if (next) return "current";
  return "earlier";
}

function MilestoneBadge({ row }: { row: MilestoneRow }) {
  const m = row.milestone;
  const status = m.status ?? "planned";
  if (status === "done") {
    return <Badge tone="good">{m.status_actor === "provider_verified" ? "Completed in Google Tasks" : "Done · by you"}</Badge>;
  }
  if (status === "proposed") return <Badge tone="warning">Proposed</Badge>;
  if (status === "skipped" || status === "obsolete") return <Badge tone="excluded">{MILESTONE_STATUS[status]}</Badge>;
  return <Badge tone="primary">{MILESTONE_STATUS[status]}</Badge>;
}

/**
 * The goal's milestones in order on a time rail (wireframe §19b; REQ-4.13-03): proposed ones
 * stay proposed until the user confirms them; done says who marked it; checkpoints sit under
 * their milestone. Invalid milestones come back with their reason and are listed as left out.
 */
export function Milestones({ detail, checkpoints }: { detail: GoalDetail; checkpoints: CheckpointRow[] }) {
  const queryClient = useQueryClient();
  const goalId = detail.goal.goal_id;
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Milestone | null>(null);
  const [removing, setRemoving] = useState<Milestone | null>(null);
  const [rejected, setRejected] = useState<RejectedMilestone[]>([]);
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: goalKeys.detail(goalId) });
    void queryClient.invalidateQueries({ queryKey: goalKeys.list });
    void queryClient.invalidateQueries({ queryKey: planKeys.all });
  };
  const ifMatch = (m: Milestone) => ({ "if-match": `"${m.row_version ?? ""}"` });
  const add = useMutation({
    mutationFn: (f: MilestoneFields) =>
      unwrap(api().POST("/api/v1/goals/{goal_id}/milestones", { params: { path: { goal_id: goalId } }, body: { milestones: [toBody(f)] } })),
    onSuccess: (out) => {
      setRejected(out.rejected);
      if (out.created.length > 0) setAdding(false);
      refresh();
    },
  });
  const edit = useMutation({
    mutationFn: ({ m, f }: { m: Milestone; f: MilestoneFields }) =>
      unwrap(
        api().PUT("/api/v1/milestones/{milestone_id}", {
          params: { path: { milestone_id: m.milestone_id }, header: ifMatch(m) },
          body: toBody(f),
        }),
      ),
    onSuccess: () => {
      setEditing(null);
      refresh();
    },
  });
  const act = useMutation({
    mutationFn: async ({ m, action }: { m: Milestone; action: "confirm" | "done" | "remove" }) => {
      const path = { milestone_id: m.milestone_id };
      if (action === "confirm") return unwrap(api().POST("/api/v1/milestones/{milestone_id}/confirm", { params: { path, header: ifMatch(m) } }));
      if (action === "done")
        return unwrap(api().POST("/api/v1/milestones/{milestone_id}/status", { params: { path, header: ifMatch(m) }, body: { status: "done" } }));
      return unwrap(api().DELETE("/api/v1/milestones/{milestone_id}", { params: { path, header: ifMatch(m) } }));
    },
    onSuccess: () => {
      setRemoving(null);
      refresh();
    },
  });

  const rows = [...detail.milestones].sort((a, b) => a.milestone.order_index - b.milestone.order_index);
  const titles = new Map(rows.map((r) => [r.milestone.milestone_id, r.milestone.title]));
  const nextId = rows.find((r) => ["planned", "in_progress"].includes(r.milestone.status ?? "planned"))?.milestone.milestone_id;
  const closed = ["completed", "abandoned"].includes(detail.goal.status ?? "draft");
  const items: TimeRailItem[] = rows.map((row) => {
    const m = row.milestone;
    const status = m.status ?? "planned";
    const after = (m.depends_on ?? []).map((d) => titles.get(d)).filter(Boolean);
    const own = checkpoints.filter((c) => c.checkpoint.milestone_id === m.milestone_id);
    return {
      id: m.milestone_id,
      value: m.title,
      state: railState(row, m.milestone_id === nextId),
      badge: <MilestoneBadge row={row} />,
      when: (
        <span className="flex flex-wrap items-center gap-2">
          <DueChip due={m.due} overdue={row.overdue} />
          {m.estimate_hours != null ? <span>{hoursText(m.estimate_hours)}</span> : null}
        </span>
      ),
      meta: (
        <>
          {m.completion_condition ? <p>Done when: {m.completion_condition}</p> : null}
          {after.length > 0 ? <p>After {after.map((t) => `“${t}”`).join(", ")}</p> : null}
        </>
      ),
      children: (
        <div className="mt-1 flex flex-col gap-2">
          {!closed && status !== "done" && status !== "skipped" && status !== "obsolete" ? (
            <div className="flex flex-wrap gap-1">
              {status === "proposed" ? (
                <Button size="sm" variant="primary" disabled={act.isPending} onClick={() => act.mutate({ m, action: "confirm" })}
                  aria-label={`Confirm milestone ${m.title}`}>
                  Confirm
                </Button>
              ) : (
                <Button size="sm" variant="outline" disabled={act.isPending} onClick={() => act.mutate({ m, action: "done" })}
                  aria-label={`Mark ${m.title} done`}>
                  Mark done
                </Button>
              )}
              <Button size="sm" variant="ghost" onClick={() => setEditing(m)} aria-label={`Edit milestone ${m.title}`}>
                Edit
              </Button>
              {status === "proposed" ? (
                <Button size="sm" variant="ghost" onClick={() => setRemoving(m)} aria-label={`Remove milestone ${m.title}`}>
                  Remove
                </Button>
              ) : null}
            </div>
          ) : null}
          {own.map((c) => (
            <CheckpointCard key={c.checkpoint.checkpoint_id} row={c} showGoal={false} />
          ))}
        </div>
      ),
    };
  });

  return (
    <section aria-labelledby="milestones-title" className="flex flex-col gap-3 rounded-lg border bg-card p-5 shadow-xs">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="milestones-title" className="text-h3 font-semibold">
          Milestones
        </h2>
        {!closed ? (
          <Button size="sm" variant="outline" className="ml-auto" onClick={() => setAdding(true)}>
            <Plus aria-hidden />
            Add milestone
          </Button>
        ) : null}
      </div>
      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No milestones yet. Add one, or run Plan my week and Autonoetic may propose some for you to confirm.
        </p>
      ) : (
        <TimeRail items={items} label={`Milestones of ${detail.goal.title}`} />
      )}
      {rejected.length > 0 ? (
        <Alert variant="warning">
          <AlertTitle>Left out</AlertTitle>
          <AlertDescription>
            <ul className="flex flex-col gap-1">
              {rejected.map((r) => (
                <li key={r.ref}>
                  “{r.title}”: {r.reasons.map((x) => x.message).join("; ")}
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}
      {act.isError ? <p role="alert" className="text-sm text-destructive">{describeError(act.error)}</p> : null}

      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent>
          <DialogTitle>Add a milestone</DialogTitle>
          <DialogDescription>Its date must fall before the goal&apos;s due date.</DialogDescription>
          <MilestoneForm initial={fieldsOf()} submitLabel="Add" pending={add.isPending} error={add.error}
            onSubmit={(f) => add.mutate(f)} onCancel={() => setAdding(false)} />
        </DialogContent>
      </Dialog>
      <Dialog open={editing !== null} onOpenChange={(open) => (open ? null : setEditing(null))}>
        <DialogContent>
          <DialogTitle>Edit milestone</DialogTitle>
          <DialogDescription>{editing?.title}</DialogDescription>
          {editing ? (
            <MilestoneForm initial={fieldsOf(editing)} submitLabel="Save" pending={edit.isPending} error={edit.error}
              onSubmit={(f) => edit.mutate({ m: editing, f })} onCancel={() => setEditing(null)} />
          ) : null}
        </DialogContent>
      </Dialog>
      <AlertDialog open={removing !== null} onOpenChange={(open) => (open ? null : setRemoving(null))}>
        <AlertDialogContent>
          <AlertDialogTitle>Remove this milestone?</AlertDialogTitle>
          <AlertDialogDescription>“{removing?.title}” is removed from the goal. The goal&apos;s history keeps a note of it. You can&apos;t undo this, but you can add the milestone again.</AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction destructive onClick={() => removing && act.mutate({ m: removing, action: "remove" })}>
              Remove
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
