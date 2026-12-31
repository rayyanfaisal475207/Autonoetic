"use client";

import { useId, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { describeError } from "@/lib/api";
import type { Goal } from "@/lib/goals";

export interface GoalFields {
  title: string;
  target_date: string | null;
  completion_condition: string | null;
  priority: NonNullable<Goal["priority"]>;
}

export function emptyFields(goal?: Partial<Goal>): GoalFields {
  return {
    title: goal?.title ?? "",
    target_date: goal?.target_date ?? null,
    completion_condition: goal?.completion_condition ?? null,
    priority: goal?.priority ?? "normal",
  };
}

/**
 * Create or edit a goal (wireframe §19a "New goal"). Saving never starts a goal: a new one is a
 * draft until the user confirms it and its completion condition (REQ-4.13-02).
 */
export function GoalDialog({
  open,
  onOpenChange,
  title,
  description,
  ...form
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  initial: GoalFields;
  submitLabel: string;
  pending: boolean;
  error: unknown;
  onSubmit: (fields: GoalFields) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogTitle>{title}</DialogTitle>
        {description ? <DialogDescription>{description}</DialogDescription> : <DialogDescription className="sr-only">{title}</DialogDescription>}
        {/* Mounted only while open, so each opening starts from what is saved. */}
        <GoalForm {...form} onCancel={() => onOpenChange(false)} />
      </DialogContent>
    </Dialog>
  );
}

function GoalForm({
  initial,
  submitLabel,
  pending,
  error,
  onSubmit,
  onCancel,
}: {
  initial: GoalFields;
  submitLabel: string;
  pending: boolean;
  error: unknown;
  onSubmit: (fields: GoalFields) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const [fields, setFields] = useState(initial);
  const [noDate, setNoDate] = useState(initial.target_date === null);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit({
      ...fields,
      title: fields.title.trim(),
      completion_condition: fields.completion_condition?.trim() || null,
      target_date: noDate ? null : fields.target_date || null,
    });
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`${id}-title`}>Goal</Label>
        <Input id={`${id}-title`} required maxLength={200} value={fields.title}
          onChange={(e) => setFields({ ...fields, title: e.target.value })} />
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`${id}-date`}>Due date</Label>
        <div className="flex flex-wrap items-center gap-3">
          <Input id={`${id}-date`} type="date" className="w-44" disabled={noDate} value={fields.target_date ?? ""}
            onChange={(e) => setFields({ ...fields, target_date: e.target.value || null })} />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={noDate} onChange={(e) => setNoDate(e.target.checked)} />
            No due date
          </label>
        </div>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`${id}-done`}>Done when</Label>
        <Textarea id={`${id}-done`} rows={2} maxLength={500} aria-describedby={`${id}-done-hint`}
          value={fields.completion_condition ?? ""}
          onChange={(e) => setFields({ ...fields, completion_condition: e.target.value })} />
        <p id={`${id}-done-hint`} className="text-small text-muted-foreground">
          How you will know it is done. A goal starts only after you confirm this.
        </p>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`${id}-priority`}>Priority</Label>
        <Select id={`${id}-priority`} wrapperClassName="w-44" value={fields.priority}
          onChange={(e) => setFields({ ...fields, priority: e.target.value as GoalFields["priority"] })}>
          <option value="low">Low</option>
          <option value="normal">Normal</option>
          <option value="high">High</option>
        </Select>
      </div>
      {error ? <p role="alert" className="text-sm text-destructive">{describeError(error)}</p> : null}
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" loading={pending} disabled={pending || !fields.title.trim()}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}
