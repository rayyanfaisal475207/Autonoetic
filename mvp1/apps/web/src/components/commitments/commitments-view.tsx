"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { describeError, queryKeys, type CommitmentView } from "@/lib/api";
import {
  type CommitmentFilter,
  confirmOwner,
  dueText,
  fetchCommitments,
  markNotMine,
  ownerChoices,
  ownerText,
  setStatus,
  STATE_TEXT,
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
    <fieldset className="flex flex-col gap-2">
      <legend className="text-sm font-medium">Who owns this?</legend>
      <div className="flex flex-wrap gap-4 text-sm">
        {[...choices, { id: SOMEONE_ELSE, label: "Someone else", isSelf: false }].map((c) => (
          <label key={c.id} className="flex items-center gap-2">
            <input
              type="radio"
              name={name}
              value={c.id}
              checked={choice === c.id}
              onChange={() => setChoice(c.id)}
              className="size-4"
            />
            {c.label}
          </label>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={busy || choice === null} onClick={confirm}>
          Confirm owner
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={onNotMine}>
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
      className="flex flex-wrap items-end gap-2"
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

function Item({ item, onDone }: { item: CommitmentView; onDone: (text: string) => void }) {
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
  const busy = act.isPending;
  const open = item.status === "open";
  return (
    <li>
      <article aria-labelledby={titleId} className="flex flex-col gap-2 rounded-md border p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id={titleId} className="text-base font-semibold">{item.description}</h2>
          <p className="text-sm">{`${whoShort(item)} · ${dueText(item)}`}</p>
        </div>
        {item.evidence.map((e) => (
          <figure key={e.evidence_id} className="text-sm">
            <blockquote className="border-l-2 pl-3 italic">&ldquo;{e.quote}&rdquo;</blockquote>
            <figcaption className="text-xs text-muted-foreground">
              {e.role === "status_update" ? "Status from " : "From "}
              {e.document_title}
            </figcaption>
          </figure>
        ))}
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>Owner: {ownerText(item)}</span>
          <Badge tone={item.state === "owner_unclear" ? "warning" : "neutral"}>{STATE_TEXT[item.state]}</Badge>
          {item.status !== "open" ? <Badge>{item.status === "done" ? "Done" : "Cancelled"}</Badge> : null}
        </div>
        {item.state === "awaiting_others" ? (
          <p className="text-xs text-muted-foreground">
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
              Mark done
            </Button>
          ) : null}
          {!open ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act.mutate(() => setStatus(item, "open"))}>
              Reopen
            </Button>
          ) : null}
        </div>
        {act.isError ? <p role="alert" className="text-sm text-destructive">{describeError(act.error)}</p> : null}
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
      <Label htmlFor={id}>{label}</Label>
      <select
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value as T)}
        className="h-8 rounded-md border bg-background px-2"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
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
  const list = useQuery({
    queryKey: queryKeys.commitmentList(view, status),
    queryFn: () => fetchCommitments(view, status),
  });
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Commitments</h1>
        <p className="text-sm text-muted-foreground">
          What you and others said you would do, with the text it came from. An unclear owner is never guessed:
          you decide. Autonoetic never contacts anyone about these.
        </p>
      </div>
      <div role="group" aria-label="Filter commitments" className="flex flex-wrap gap-4">
        <Select label="Whose" value={view} options={VIEW_OPTIONS} onChange={setView} />
        <Select label="Status" value={status} options={STATUS_OPTIONS} onChange={setStatusFilter} />
      </div>
      <div aria-live="polite">{done ? <p role="status" className="text-sm">{done}</p> : null}</div>
      {list.isPending ? <Pending label="Loading commitments" /> : null}
      {list.isError ? <PanelError error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.isSuccess && list.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">No commitments here.</p>
      ) : null}
      {list.isSuccess && list.data.length > 0 ? (
        <ul className="flex flex-col gap-4" aria-label="Commitments">
          {list.data.map((item) => (
            <Item key={item.id} item={item} onDone={setDone} />
          ))}
        </ul>
      ) : null}
    </div>
  );
}
