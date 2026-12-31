"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Clock } from "lucide-react";
import { useId, useState, type FormEvent } from "react";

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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, describeError, queryKeys, unwrap } from "@/lib/api";
import { formatDue } from "@/lib/due";
import {
  CHECKIN_TEXT,
  type CheckInOption,
  type CheckpointReport,
  type CheckpointRow,
  type GoalDetail,
  goalKeys,
  REPORT_TEXT,
} from "@/lib/goals";
import { formatWhen } from "@/lib/memory";
import { planKeys } from "@/lib/plans";
import { cn } from "@/lib/utils";

/** The "Why now" line every proactive item carries (wireframe §18b). */
export function WhyNow({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <p className={cn("flex w-fit items-start gap-2 rounded-lg bg-state-possible-soft px-3 py-1.5 text-sm text-foreground", className)}>
      <Clock aria-hidden className="mt-0.5 size-4 shrink-0 text-state-possible" />
      <span>{children}</span>
    </p>
  );
}

const REPORTS: CheckpointReport[] = ["done", "partly", "not_done", "skip"];

function whyNow(row: CheckpointRow): string {
  const at = formatWhen(row.checkpoint.planned_for);
  return row.checkpoint.trigger === "session_end" ? `Why now: the session ended (${at}).` : `Why now: it is due ${at}.`;
}

/**
 * A checkpoint (wireframe §21a; REQ-4.13-12): a short question after a planned session or when
 * a milestone falls due. Done on a session never closes the milestone by itself: the user says
 * so separately (REQ-4.13-02).
 */
export function CheckpointCard({ row, showGoal = true }: { row: CheckpointRow; showGoal?: boolean }) {
  const queryClient = useQueryClient();
  const id = useId();
  const cp = row.checkpoint;
  const [report, setReport] = useState<CheckpointReport | null>(null);
  const [milestoneDone, setMilestoneDone] = useState(false);
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api().POST("/api/v1/checkpoints/{checkpoint_id}", {
          params: { path: { checkpoint_id: cp.checkpoint_id } },
          body: { report, milestone_done: report === "done" && milestoneDone },
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["checkpoints"] });
      void queryClient.invalidateQueries({ queryKey: goalKeys.all });
      void queryClient.invalidateQueries({ queryKey: planKeys.all });
    },
  });
  const title = cp.trigger === "session_end" ? "How did it go?" : "Milestone due";
  const subject = [row.milestone_title, showGoal ? row.goal_title : null].filter(Boolean).join(" · ") || row.goal_title;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (report) save.mutate();
  };
  if (cp.report_source === "provider_verified") {
    return (
      <article aria-labelledby={`${id}-title`} className="flex flex-col gap-1.5 rounded-lg border bg-card p-4">
        <h3 id={`${id}-title`} className="text-sm font-semibold">
          {subject}
        </h3>
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <Badge tone="good">Completed in Google Tasks</Badge>
          checked with Google{cp.reported_at ? `, ${formatWhen(cp.reported_at)}` : ""}. No question needed.
        </p>
      </article>
    );
  }
  return (
    <article aria-labelledby={`${id}-title`} className="flex flex-col gap-2.5 rounded-lg border bg-card p-4">
      <div className="flex flex-col gap-0.5">
        <h3 id={`${id}-title`} className="text-sm font-semibold">
          {title}
        </h3>
        <p className="text-sm text-muted-foreground">{subject}</p>
      </div>
      <WhyNow>{whyNow(row)}</WhyNow>
      {save.isSuccess ? (
        <p role="status" className="text-sm">
          Saved: {REPORT_TEXT[report!]}. Your plan is being updated.
        </p>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-2.5">
          <fieldset className="flex flex-wrap gap-x-4 gap-y-1.5">
            <legend className="sr-only">How it went: {subject}</legend>
            {REPORTS.map((r) => (
              <label key={r} className="flex cursor-pointer items-center gap-1.5 text-sm">
                <input type="radio" name={`${id}-report`} value={r} checked={report === r} onChange={() => setReport(r)} />
                {REPORT_TEXT[r]}
              </label>
            ))}
          </fieldset>
          {report === "done" && cp.milestone_id ? (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={milestoneDone} onChange={(e) => setMilestoneDone(e.target.checked)} />
              The milestone{row.milestone_title ? ` “${row.milestone_title}”` : ""} is finished too
            </label>
          ) : null}
          <div className="flex items-center gap-2">
            <Button type="submit" size="sm" variant="primary" disabled={!report || save.isPending} loading={save.isPending}>
              Save
            </Button>
          </div>
          {save.isError ? <p role="alert" className="text-sm text-destructive">{describeError(save.error)}</p> : null}
        </form>
      )}
    </article>
  );
}

/**
 * A drift check-in (wireframe §21b; REQ-4.13-14): keep going, change it, or archive. Neutral
 * words only, nothing about effort or habits (REQ-4.14-08). Archive sets the goal to
 * abandoned; a changed goal cannot be archived from here (M3-09), so it offers the other two.
 */
export function CheckInCard({ detail, reason }: { detail: GoalDetail; reason: string }) {
  const queryClient = useQueryClient();
  const id = useId();
  const goal = detail.goal;
  const options: CheckInOption[] = goal.status === "changed" ? ["recommit", "adjust"] : ["recommit", "adjust", "archive"];
  const [adjusting, setAdjusting] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [target, setTarget] = useState(goal.target_date ?? "");
  const open = detail.milestones.filter((m) => ["planned", "in_progress"].includes(m.milestone.status ?? "planned"));
  const [dates, setDates] = useState<Record<string, string>>({});
  const [done, setDone] = useState<string | null>(null);
  const answer = useMutation({
    mutationFn: (option: CheckInOption) =>
      unwrap(
        api().POST("/api/v1/goals/{goal_id}/check-in", {
          params: { path: { goal_id: goal.goal_id }, header: { "if-match": `"${goal.row_version ?? ""}"` } },
          body:
            option === "adjust"
              ? {
                  option,
                  ...(target && target !== goal.target_date ? { target_date: target } : {}),
                  milestones: Object.entries(dates)
                    .filter(([, due]) => due)
                    .map(([milestone_id, due]) => ({ milestone_id, due })),
                }
              : { option },
        }),
      ),
    onSuccess: (next, option) => {
      queryClient.setQueryData(goalKeys.detail(goal.goal_id), next);
      void queryClient.invalidateQueries({ queryKey: goalKeys.all });
      void queryClient.invalidateQueries({ queryKey: queryKeys.notifications });
      setAdjusting(false);
      setDone(
        option === "archive"
          ? "Archived. The goal is no longer planned; its history is kept."
          : option === "adjust"
            ? "Changed. The next plan uses the new dates."
            : "Noted. It stays in your plans.",
      );
    },
  });
  const submitAdjust = (event: FormEvent) => {
    event.preventDefault();
    answer.mutate("adjust");
  };
  return (
    <article aria-labelledby={`${id}-title`} className="flex flex-col gap-2.5 rounded-lg border bg-card p-4">
      <h3 id={`${id}-title`} className="text-sm font-semibold">
        Check in: {goal.title}
      </h3>
      <p className="text-sm">{reason} Do you still want this goal?</p>
      {done ? (
        <p role="status" className="text-sm">
          {done}
        </p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {options.map((o) => (
            <Button
              key={o}
              size="sm"
              variant={o === "recommit" ? "primary" : "outline"}
              disabled={answer.isPending}
              aria-expanded={o === "adjust" ? adjusting : undefined}
              aria-controls={o === "adjust" ? `${id}-adjust` : undefined}
              onClick={() => (o === "adjust" ? setAdjusting((v) => !v) : o === "archive" ? setArchiving(true) : answer.mutate(o))}
            >
              {CHECKIN_TEXT[o]}
            </Button>
          ))}
        </div>
      )}
      {adjusting && !done ? (
        <form id={`${id}-adjust`} onSubmit={submitAdjust} className="flex flex-col gap-3 rounded-lg border bg-surface-sunken p-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`${id}-target`}>New due date for the goal</Label>
            <Input id={`${id}-target`} type="date" className="w-44" value={target} onChange={(e) => setTarget(e.target.value)} />
          </div>
          {open.map((m) => (
            <div key={m.milestone.milestone_id} className="flex flex-col gap-1.5">
              <Label htmlFor={`${id}-${m.milestone.milestone_id}`}>
                New date for “{m.milestone.title}”
                {m.milestone.due ? <span className="font-normal text-muted-foreground"> (now {formatDue(m.milestone.due)})</span> : null}
              </Label>
              <Input id={`${id}-${m.milestone.milestone_id}`} type="date" className="w-44"
                value={dates[m.milestone.milestone_id] ?? ""}
                onChange={(e) => setDates({ ...dates, [m.milestone.milestone_id]: e.target.value })} />
            </div>
          ))}
          <div className="flex gap-2">
            <Button type="submit" size="sm" variant="primary" loading={answer.isPending} disabled={answer.isPending}>
              Save the change
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setAdjusting(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : null}
      {answer.isError ? <p role="alert" className="text-sm text-destructive">{describeError(answer.error)}</p> : null}
      <AlertDialog open={archiving} onOpenChange={setArchiving}>
        <AlertDialogContent>
          <AlertDialogTitle>Archive this goal?</AlertDialogTitle>
          <AlertDialogDescription>
            It is marked abandoned: it stops being planned and you get no more reminders for it. Its history is kept.
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction destructive onClick={() => answer.mutate("archive")}>
              Archive
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </article>
  );
}

/** The reason for a check-in, from what the goal shows: an overdue goal or milestone. Drift
 * found without a date (no activity, put-off suggestions) arrives as a feed item instead. */
export function checkInReason(detail: GoalDetail): string | null {
  if (detail.overdue) return `Its date has passed (${formatDue(detail.goal.target_date)}) and it isn't marked done.`;
  if (detail.milestones_overdue > 0) {
    return detail.milestones_overdue === 1
      ? "One milestone's date has passed and it isn't marked done."
      : `${detail.milestones_overdue} milestones' dates have passed and they aren't marked done.`;
  }
  return null;
}
