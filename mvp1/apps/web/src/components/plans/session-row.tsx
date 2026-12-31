"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Clock, Quote } from "lucide-react";
import Link from "next/link";
import { useId, useState, type FormEvent } from "react";

import { CitationChip } from "@/components/memory-ui/citation-chip";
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
import { api, describeError, unwrap } from "@/lib/api";
import type { GoalEvidence } from "@/lib/goals";
import {
  fromLocalInput,
  type Plan,
  planKeys,
  type PlanSession,
  type PlanSessionDetail,
  SESSION_STATUS,
  slotText,
  timeRange,
  toLocalInput,
} from "@/lib/plans";

/** What a plan cites, resolved from the goals it plans (their sources' quotes). */
export type EvidenceIndex = ReadonlyMap<string, GoalEvidence>;

/** Citations of a plan item: each opens what it rests on. Evidence the user typed (a goal or
 * milestone they entered) has no document behind it, and says so. */
export function PlanCitations({
  evidenceIds,
  observationIds = [],
  evidence,
  label,
}: {
  evidenceIds: readonly string[];
  observationIds?: readonly string[];
  evidence: EvidenceIndex;
  label: string;
}) {
  const [open, setOpen] = useState<number | null>(null);
  if (evidenceIds.length === 0 && observationIds.length === 0) return null;
  const shown = open === null ? null : evidence.get(evidenceIds[open]!);
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      {evidenceIds.map((id, i) => (
        <CitationChip key={id} label={i + 1} aria-label={`Evidence ${i + 1} for ${label}: ${evidence.get(id)?.document_title ?? "what you entered"}`}
          onClick={() => setOpen(i)} />
      ))}
      {observationIds.length > 0 ? (
        <Link href="/observations" className="text-small text-primary underline-offset-4 hover:underline">
          your usual work time (observed)
        </Link>
      ) : null}
      <Dialog open={open !== null} onOpenChange={(o) => (o ? null : setOpen(null))}>
        <DialogContent>
          <DialogTitle>Evidence {open === null ? "" : open + 1}</DialogTitle>
          <DialogDescription>{label}</DialogDescription>
          {shown ? (
            <div className="flex flex-col gap-2">
              <p className="text-small text-muted-foreground">
                {shown.document_title}, version {shown.version_no}
              </p>
              <blockquote className="flex gap-2 border-l-2 border-evidence/40 pl-3 font-serif text-sm">
                <Quote aria-hidden className="size-3.5 shrink-0 text-evidence" />
                <span>{shown.quote}</span>
              </blockquote>
            </div>
          ) : (
            <p className="text-sm">What you entered in Autonoetic: the goal or milestone this session works on.</p>
          )}
        </DialogContent>
      </Dialog>
    </span>
  );
}

function EditDialog({
  session,
  title,
  pending,
  error,
  onSave,
  onCancel,
}: {
  session: PlanSession;
  title: string;
  pending: boolean;
  error: unknown;
  onSave: (start: string, end: string) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const [start, setStart] = useState(toLocalInput(session.start));
  const [end, setEnd] = useState(toLocalInput(session.end));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSave(fromLocalInput(start), fromLocalInput(end));
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">{title}</p>
      <div className="flex flex-wrap gap-4">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-start`}>Start</Label>
          <Input id={`${id}-start`} type="datetime-local" required value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-end`}>End</Label>
          <Input id={`${id}-end`} type="datetime-local" required value={end} onChange={(e) => setEnd(e.target.value)} />
        </div>
      </div>
      <p className="text-small text-muted-foreground">
        Your own times are not checked against your calendar or quiet hours. A session lasts at most 12 hours.
      </p>
      {error ? <p role="alert" className="text-sm text-destructive">{describeError(error)}</p> : null}
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" loading={pending} disabled={pending}>
          Save and accept
        </Button>
      </div>
    </form>
  );
}

/**
 * One proposed session (wireframe §20 `SessionRow`; REQ-4.13-08, -09, -11): its time, milestone
 * and goal, why it was placed there in plain words with its evidence, and accept, edit or
 * reject. Nothing is scheduled before the user accepts; adding it to a calendar is a separate
 * step that, in MVP 3, writes nothing to the provider (WORK_PLAN D-03).
 */
export function SessionRow({
  plan,
  session,
  detail,
  evidence,
  open,
}: {
  plan: Plan;
  session: PlanSession;
  detail: PlanSessionDetail | undefined;
  evidence: EvidenceIndex;
  open: boolean;
}) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const what = [detail?.milestone_title, detail?.goal_title].filter(Boolean).join(" · ") || "Work session";
  const label = `${what}, ${slotText(session.start, session.end)}`;
  const update = (next: Plan) => {
    queryClient.setQueryData<Plan[]>(planKeys.list, (old) => old?.map((p) => (p.plan.proposal_id === next.plan.proposal_id ? next : p)));
    void queryClient.invalidateQueries({ queryKey: planKeys.list });
  };
  const path = { plan_id: plan.plan.proposal_id, plan_session_id: session.session_id };
  const decide = useMutation({
    mutationFn: (d: { action: "accept" | "reject"; start?: string; end?: string }) =>
      d.action === "reject"
        ? unwrap(api().POST("/api/v1/plans/{plan_id}/sessions/{plan_session_id}/reject", { params: { path } }))
        : unwrap(
            api().POST("/api/v1/plans/{plan_id}/sessions/{plan_session_id}/accept", {
              params: { path },
              body: d.start && d.end ? { start: d.start, end: d.end } : null,
            }),
          ),
    onSuccess: (next) => {
      setEditing(false);
      update(next);
    },
  });
  const calendar = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/plans/{plan_id}/sessions/{plan_session_id}/calendar", { params: { path } })),
    onSuccess: () => {
      setDrafting(false);
      void queryClient.invalidateQueries({ queryKey: planKeys.list });
    },
  });
  const status = session.status ?? "proposed";
  const decided = Boolean(session.decision) || status !== "proposed";
  const reasons = detail?.explanation ?? [];
  const drafted = detail?.calendar_draft_at || calendar.isSuccess;
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-medium tabular">{timeRange(session.start, session.end)}</span>
        <span className="text-sm">{what}</span>
        {decided ? <Badge tone={SESSION_STATUS[status].tone}>{session.decision === "edit" ? "Accepted at your times" : SESSION_STATUS[status].text}</Badge> : null}
      </div>
      {reasons.length > 0 ? (
        <p className="flex items-start gap-2 text-sm">
          <Clock aria-hidden className="mt-0.5 size-4 shrink-0 text-state-possible" />
          <span>
            Why: {reasons.join("; ")}{" "}
            <PlanCitations evidenceIds={session.evidence_ids} observationIds={session.observation_ids} evidence={evidence} label={label} />
          </span>
        </p>
      ) : (
        <PlanCitations evidenceIds={session.evidence_ids} observationIds={session.observation_ids} evidence={evidence} label={label} />
      )}
      {!decided && open ? (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="primary" disabled={decide.isPending} onClick={() => decide.mutate({ action: "accept" })} aria-label={`Accept ${label}`}>
            Accept
          </Button>
          <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => setEditing(true)} aria-label={`Edit ${label}`}>
            Edit
          </Button>
          <Button size="sm" variant="ghost" disabled={decide.isPending} onClick={() => decide.mutate({ action: "reject" })} aria-label={`Reject ${label}`}>
            Reject
          </Button>
        </div>
      ) : null}
      {status === "scheduled" ? (
        drafted ? (
          <p role="status" className="text-small text-muted-foreground">
            Calendar draft saved. Nothing was written to your Google Calendar.
          </p>
        ) : (
          <Button size="sm" variant="outline" className="w-fit" onClick={() => setDrafting(true)} aria-label={`Add ${label} to calendar`}>
            Add to calendar…
          </Button>
        )
      ) : null}
      {decide.isError ? <p role="alert" className="text-sm text-destructive">{describeError(decide.error)}</p> : null}
      {calendar.isError ? <p role="alert" className="text-sm text-destructive">{describeError(calendar.error)}</p> : null}
      <Dialog open={editing} onOpenChange={setEditing}>
        <DialogContent>
          <DialogTitle>Change this session</DialogTitle>
          <DialogDescription className="sr-only">New start and end for {label}</DialogDescription>
          <EditDialog session={session} title={what} pending={decide.isPending} error={decide.error}
            onSave={(start, end) => decide.mutate({ action: "accept", start, end })} onCancel={() => setEditing(false)} />
        </DialogContent>
      </Dialog>
      <AlertDialog open={drafting} onOpenChange={setDrafting}>
        <AlertDialogContent>
          <AlertDialogTitle>Add to calendar?</AlertDialogTitle>
          <AlertDialogDescription>
            Draft event: {what}, {slotText(session.start, session.end)}. Nothing is written to your Google Calendar yet.
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => calendar.mutate()}>Save draft</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </li>
  );
}
