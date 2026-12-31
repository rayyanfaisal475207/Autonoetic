"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleHelp, Clock, FlaskConical, Link2, Quote, RotateCcw, ShieldCheck, Trash2, UserRound, UserX } from "lucide-react";
import { useId, useState } from "react";

import { StateBadge } from "@/components/memory-ui/state-badge";
import { PanelError } from "@/components/panel-state";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { Select as NativeSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { cn } from "@/lib/utils";
import { describeError, queryKeys, type CommitmentView } from "@/lib/api";
import {
  type CommitmentFilter,
  confirmOwner,
  deleteCommitment,
  dueText,
  fetchCommitments,
  fetchLinkableGoals,
  linkCommitment,
  markNotMine,
  ownerChoices,
  ownerText,
  setStatus,
  STATE_TEXT,
  statusEvidenceText,
  STATUS_OPTIONS,
  type StatusFilter,
  VIEW_OPTIONS,
} from "@/lib/commitments";

const SOMEONE_ELSE = "someone-else";

function OwnerQuestion({
  item,
  busy,
  onConfirm,
  onNotMine,
}: {
  item: CommitmentView;
  busy: boolean;
  onConfirm: (choice: { owner_entity_id?: string; owner_is_me?: boolean }) => void;
  onNotMine: () => void;
}) {
  const name = useId();
  const [choice, setChoice] = useState<string | null>(null);
  const choices = ownerChoices(item);
  const confirm = () => {
    if (choice === SOMEONE_ELSE) return onNotMine();
    const picked = choices.find((c) => c.id === choice);
    if (picked) onConfirm(picked.isSelf ? { owner_is_me: true } : { owner_entity_id: picked.id });
  };
  return (
    <fieldset className="flex flex-col gap-3 rounded-lg border border-state-possible/30 bg-state-possible-soft/50 p-3">
      <legend className="sr-only">Who owns this?</legend>
      <p aria-hidden className="flex items-center gap-1.5 text-sm font-medium">
        <CircleHelp className="size-4 text-state-possible" />
        Who owns this?
      </p>
      <div className="flex flex-wrap gap-2 text-sm">
        {[...choices, { id: SOMEONE_ELSE, label: "Someone else", isSelf: false }].map((c) => (
          <label
            key={c.id}
            className={cn(
              "flex cursor-pointer items-center gap-2 rounded-full border bg-card px-3 py-1.5 transition-colors has-[:checked]:border-primary has-[:checked]:bg-primary-soft has-[:checked]:text-primary-soft-foreground has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring",
            )}
          >
            <input
              type="radio"
              name={name}
              value={c.id}
              checked={choice === c.id}
              onChange={() => setChoice(c.id)}
              className="size-4 focus-visible:outline-none"
            />
            {c.label}
          </label>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="primary" disabled={busy || choice === null} onClick={confirm}>
          <Check aria-hidden />
          Confirm owner
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={onNotMine}>
          <UserX aria-hidden />
          Not mine
        </Button>
      </div>
    </fieldset>
  );
}

function DueForm({ busy, onSave, onCancel }: { busy: boolean; onSave: (due: string) => void; onCancel: () => void }) {
  const id = useId();
  const [due, setDue] = useState("");
  return (
    <form
      className="flex flex-wrap items-end gap-2 rounded-lg bg-surface-sunken p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (due.trim()) onSave(due.trim());
      }}
    >
      <div className="flex flex-col gap-1">
        <Label htmlFor={id}>Due date</Label>
        <Input id={id} value={due} onChange={(e) => setDue(e.target.value)} placeholder="Friday 9 January 2026" />
      </div>
      <Button size="sm" type="submit" disabled={busy || !due.trim()}>
        Save date
      </Button>
      <Button size="sm" type="button" variant="outline" onClick={onCancel}>
        Cancel
      </Button>
    </form>
  );
}

/** Link the commitment to one of the user's goals (REQ-4.19-04). */
function GoalLink({ item, busy, onLink }: { item: CommitmentView; busy: boolean; onLink: (goalId: string | null) => void }) {
  const id = useId();
  const goals = useQuery({ queryKey: ["goals", "linkable"], queryFn: fetchLinkableGoals, staleTime: 60_000 });
  if (!goals.isSuccess || (goals.data.length === 0 && !item.goal_id)) return null;
  return (
    <div className="flex items-center gap-2 text-sm">
      <Label htmlFor={id} className="flex items-center gap-1 text-muted-foreground">
        <Link2 aria-hidden className="size-3.5" />
        Goal
      </Label>
      <NativeSelect
        id={id}
        value={item.goal_id ?? ""}
        disabled={busy}
        onChange={(e) => onLink(e.target.value || null)}
        className="h-8"
        wrapperClassName="w-auto min-w-40"
      >
        <option value="">No goal</option>
        {goals.data.map((g) => (
          <option key={g.id} value={g.id}>
            {g.title}
          </option>
        ))}
      </NativeSelect>
    </div>
  );
}

/** Overdue in the conflict colour, due within two days in the possible colour (plan §7.7). */
function dueTone(item: CommitmentView, now: number): string {
  const due = item.due_at ? Date.parse(item.due_at) : item.due_date ? Date.parse(`${item.due_date}T23:59:59`) : NaN;
  if (item.status !== "open" || Number.isNaN(due)) return "bg-muted text-muted-foreground";
  if (due < now) return "bg-state-conflict-soft text-state-conflict";
  if (due - now < 2 * 24 * 3600 * 1000) return "bg-state-possible-soft text-state-possible";
  return "bg-muted text-muted-foreground";
}

function Item({ item, onDone, now }: { item: CommitmentView; onDone: (text: string) => void; now: number }) {
  const queryClient = useQueryClient();
  const [addingDue, setAddingDue] = useState(false);
  const titleId = useId();
  const act = useMutation({
    mutationFn: async (run: () => Promise<CommitmentView>) => run(),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.commitments });
      void queryClient.invalidateQueries({ queryKey: queryKeys.confirmations });
      setAddingDue(false);
      onDone(doneText(item, updated));
    },
    onError: () => void queryClient.invalidateQueries({ queryKey: queryKeys.commitments }),
  });
  const remove = useMutation({
    mutationFn: () => deleteCommitment(item),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.commitments });
      onDone(`Deleted: ${item.description}.`);
    },
  });
  const busy = act.isPending || remove.isPending;
  const open = item.status === "open";
  const evidenceText = statusEvidenceText(item);
  return (
    <li>
      <article
        aria-labelledby={titleId}
        className={cn(
          "flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-xs sm:p-5",
          item.state === "owner_unclear" && open && "border-state-possible/40",
          !open && "opacity-80",
        )}
      >
        <div className="flex items-start gap-3">
          {item.state === "owner_unclear" ? (
            <span aria-hidden className="flex size-8 shrink-0 items-center justify-center rounded-full bg-state-possible-soft text-state-possible">
              <CircleHelp className="size-4" />
            </span>
          ) : item.state === "mine" || !item.owner ? (
            <span aria-hidden className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary-soft text-primary">
              <UserRound className="size-4" />
            </span>
          ) : (
            <Avatar name={item.owner.name} />
          )}
          <div className="flex min-w-0 flex-1 flex-col gap-1.5">
            <h2 id={titleId} className="text-h3 text-pretty">{item.description}</h2>
            <p className={cn("inline-flex w-fit items-center gap-1.5 rounded-full px-2 py-0.5 text-caption font-medium tabular", dueTone(item, now))}>
              <Clock aria-hidden className="size-3.5 shrink-0" />
              {`${whoShort(item)} · ${dueText(item)}`}
            </p>
          </div>
        </div>
        {item.evidence.map((e) => (
          <figure key={e.evidence_id} className="flex flex-col gap-1 sm:pl-11">
            <blockquote className="flex gap-2 rounded-md border-l-2 border-evidence/50 bg-surface-sunken px-3 py-2 font-serif text-[0.875rem] leading-snug text-foreground">
              <Quote aria-hidden className="mt-0.5 size-3.5 shrink-0 text-evidence" />
              <span>&ldquo;{e.quote}&rdquo;</span>
            </blockquote>
            <figcaption className="text-caption text-muted-foreground">
              {e.role === "status_update" ? "Status from " : "From "}
              {e.document_title}
            </figcaption>
          </figure>
        ))}
        <div className="flex flex-wrap items-center gap-2 text-sm sm:pl-11">
          <span className="text-muted-foreground">Owner: {ownerText(item)}</span>
          {item.state === "owner_unclear" ? (
            <StateBadge state="possible">{STATE_TEXT[item.state]}</StateBadge>
          ) : (
            <Badge tone={item.state === "mine" ? "primary" : "neutral"}>{STATE_TEXT[item.state]}</Badge>
          )}
          {item.status !== "open" ? <Badge tone={item.status === "done" ? "good" : "excluded"}>{item.status === "done" ? "Done" : "Cancelled"}</Badge> : null}
          {evidenceText ? <span className="text-caption text-muted-foreground">{evidenceText}</span> : null}
        </div>
        <div className="flex flex-col gap-3 sm:pl-11 empty:hidden">
        {item.state === "awaiting_others" ? (
          <p className="flex items-center gap-1.5 text-caption text-muted-foreground">
            <ShieldCheck aria-hidden className="size-3.5 shrink-0" />
            Tracked for you only. Autonoetic never contacts {item.owner?.name ?? "them"} and sends no reminder about it.
          </p>
        ) : null}
        {item.state === "owner_unclear" && open ? (
          <OwnerQuestion
            item={item}
            busy={busy}
            onConfirm={(choice) => act.mutate(() => confirmOwner(item, choice))}
            onNotMine={() => act.mutate(() => markNotMine(item))}
          />
        ) : null}
        {addingDue ? (
          <DueForm
            busy={busy}
            onSave={(due) => act.mutate(() => confirmOwner(item, { owner_is_me: true, due }))}
            onCancel={() => setAddingDue(false)}
          />
        ) : null}
        <div className="flex flex-wrap gap-2">
          {item.state === "mine" && open && !item.due_date && !item.due_at && !addingDue ? (
            <Button size="sm" variant="outline" onClick={() => setAddingDue(true)}>
              <Clock aria-hidden />
              Add a due date
            </Button>
          ) : null}
          {item.state === "mine" && open && !item.owner_confirmed ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act.mutate(() => markNotMine(item))}>
              Not mine
            </Button>
          ) : null}
          {open && item.state !== "owner_unclear" ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act.mutate(() => setStatus(item, "done"))}>
              <Check aria-hidden />
              Mark done
            </Button>
          ) : null}
          {!open ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act.mutate(() => setStatus(item, "open"))}>
              <RotateCcw aria-hidden />
              Reopen
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => remove.mutate()} aria-label={`Delete: ${item.description}`}>
            <Trash2 aria-hidden />
            Delete
          </Button>
        </div>
        {item.state !== "not_mine" ? (
          <GoalLink item={item} busy={busy} onLink={(goalId) => act.mutate(() => linkCommitment(item, { goal_id: goalId }))} />
        ) : null}
        {act.isError ? <p role="alert" className="text-sm text-destructive">{describeError(act.error)}</p> : null}
        {remove.isError ? <p role="alert" className="text-sm text-destructive">{describeError(remove.error)}</p> : null}
        </div>
      </article>
    </li>
  );
}

function whoShort(item: CommitmentView): string {
  if (item.state === "mine") return "You";
  if (item.state === "awaiting_others" && item.owner) return item.owner.name;
  return STATE_TEXT[item.state];
}

function doneText(before: CommitmentView, after: CommitmentView): string {
  if (after.status !== before.status) {
    return after.status === "done" ? `Marked done: ${after.description}.` : `Reopened: ${after.description}.`;
  }
  if (after.state === "not_mine") return `Noted: ${after.description} isn't yours.`;
  if (after.state === "mine") {
    return after.due_confirmed && !before.due_confirmed
      ? `Saved: ${after.description} is yours, ${dueText(after)}.`
      : `Saved: ${after.description} is yours.`;
  }
  if (after.state === "awaiting_others") return `Saved: ${after.description} is awaited from ${after.owner?.name ?? "someone else"}.`;
  return "Saved.";
}

function Select<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  const id = useId();
  return (
    <div className="flex items-center gap-2 text-sm">
      <Label htmlFor={id} className="text-muted-foreground">
        {label}
      </Label>
      <NativeSelect id={id} value={value} onChange={(e) => onChange(e.target.value as T)} className="h-9" wrapperClassName="w-auto min-w-36">
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </NativeSelect>
    </div>
  );
}

/** Commitments (wireframes §13; REQ-4.12-08, REQ-4.19-04, REQ-4.19-05): an unclear owner is
 * shown as such until the user says whose it is; "Not mine" and "Awaiting others" record the
 * user's view only, and nobody is ever contacted. */
export function CommitmentsView() {
  const [view, setView] = useState<CommitmentFilter>("all");
  const [status, setStatusFilter] = useState<StatusFilter>("open");
  const [done, setDone] = useState<string | null>(null);
  const [now] = useState(() => Date.now());
  const list = useQuery({
    queryKey: queryKeys.commitmentList(view, status),
    queryFn: () => fetchCommitments(view, status),
  });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Commitments"
        description="What you and others said you would do, with the text it came from. An unclear owner is never guessed: you decide. Autonoetic never contacts anyone about these."
      />
      <p className="flex w-fit items-center gap-2 rounded-lg bg-surface-sunken px-3 py-2 text-small text-muted-foreground">
        <ShieldCheck aria-hidden className="size-4 shrink-0 text-state-current" />
        Nothing is assigned silently and no one else is contacted.
      </p>
      <p className="flex w-fit items-center gap-2 rounded-lg bg-surface-sunken px-3 py-2 text-small text-muted-foreground">
        <FlaskConical aria-hidden className="size-4 shrink-0" />
        Demonstration workflow: commitment tracking.
      </p>
      <div role="group" aria-label="Filter commitments" className="flex flex-wrap gap-4">
        <Select label="Whose" value={view} options={VIEW_OPTIONS} onChange={setView} />
        <Select label="Status" value={status} options={STATUS_OPTIONS} onChange={setStatusFilter} />
      </div>
      <div aria-live="polite">{done ? <p role="status" className="text-sm">{done}</p> : null}</div>
      {list.isPending ? (
        <div className="flex flex-col gap-3" aria-hidden>
          <Skeleton className="h-32 w-full" />
          <Skeleton className="h-32 w-full" />
        </div>
      ) : null}
      {list.isError ? <PanelError error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.isSuccess && list.data.length === 0 ? (
        <EmptyState compact description="No commitments here." />
      ) : null}
      {list.isSuccess && list.data.length > 0 ? (
        <ul className="flex flex-col gap-3" aria-label="Commitments">
          {list.data.map((item) => (
            <Item key={item.id} item={item} onDone={setDone} now={now} />
          ))}
        </ul>
      ) : null}
    </div>
  );
}
