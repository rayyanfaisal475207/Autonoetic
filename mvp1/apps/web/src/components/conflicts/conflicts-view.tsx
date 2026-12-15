"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, GitCompareArrows, Info, PartyPopper, Quote, Undo2 } from "lucide-react";
import { useId, useState } from "react";

import { SourceIcon } from "@/components/memory-ui/source";
import { PanelError } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { cn } from "@/lib/utils";
import { describeError, queryKeys, type ConflictCard as Card } from "@/lib/api";
import {
  type Answer,
  canUndo,
  cardBadge,
  cardTitle,
  choiceText,
  fetchConflicts,
  resolveCard,
  sourceText,
  undoCorrection,
  versionAuthority,
  whyText,
} from "@/lib/conflicts";
import { formatWhen } from "@/lib/memory";

function BothWrong({ busy, onSave, onCancel }: { busy: boolean; onSave: (value: string, note: string) => void; onCancel: () => void }) {
  const valueId = useId();
  const noteId = useId();
  const [value, setValue] = useState("");
  const [note, setNote] = useState("");
  return (
    <form
      className="flex flex-col gap-3 rounded-lg border bg-surface-sunken p-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) onSave(value.trim(), note.trim());
      }}
    >
      <p className="text-sm">Give the right value. It becomes your correction; the other values stay in the history.</p>
      <div className="flex flex-col gap-1">
        <Label htmlFor={valueId}>Right value</Label>
        <Input id={valueId} value={value} onChange={(e) => setValue(e.target.value)} required />
      </div>
      <div className="flex flex-col gap-1">
        <Label htmlFor={noteId}>Note or where it comes from (optional)</Label>
        <Input id={noteId} value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="primary" type="submit" disabled={busy || !value.trim()}>
          Save the right value
        </Button>
        <Button size="sm" type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function ConflictCard({ card, onDone }: { card: Card; onDone: (text: string) => void }) {
  const queryClient = useQueryClient();
  const titleId = useId();
  const [bothWrong, setBothWrong] = useState(false);
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.conflicts });
    void queryClient.invalidateQueries({ queryKey: queryKeys.facts });
  };
  const resolve = useMutation({
    mutationFn: (answer: Answer) => resolveCard(card, answer),
    onSuccess: (after) => {
      setBothWrong(false);
      refresh();
      const value = after.versions.find((v) => v.is_current)?.value_display ?? "";
      onDone(`Saved as your correction: ${cardTitle(after)} is ${value}. You can undo it for 10 minutes.`);
    },
    onError: refresh,
  });
  const undo = useMutation({
    mutationFn: () => undoCorrection(card.undo_correction_id!),
    onSuccess: () => {
      refresh();
      onDone(`Undone: ${cardTitle(card)} is back to what it was.`);
    },
    onError: refresh,
  });
  const busy = resolve.isPending || undo.isPending;
  const badge = cardBadge(card);
  const title = cardTitle(card);
  const current = card.versions.find((v) => v.is_current);
  return (
    <li>
      <article aria-labelledby={titleId} className="overflow-hidden rounded-xl border bg-card shadow-xs">
        <div className="flex flex-wrap items-center gap-3 border-b px-5 py-4">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-state-conflict-soft text-state-conflict">
            <GitCompareArrows aria-hidden className="size-4" />
          </span>
          <h2 id={titleId} className="mr-auto text-h3">{title}</h2>
          <Badge tone={badge.tone}>{badge.text}</Badge>
        </div>
        <div className="flex flex-col gap-4 p-5">
        <ul aria-label={`Values for ${title}`} className="grid gap-3 md:grid-cols-2">
          {card.versions.map((v) => (
            <li
              key={v.id}
              className={cn(
                "relative flex flex-col gap-3 rounded-lg border p-4 text-sm",
                v.is_current ? "border-primary/40 bg-primary-soft/40" : "bg-card",
              )}
            >
              {/* One line of text for assistive tech and tests ("Current: value · source · …"),
                  laid out as a label, the value large, then where it comes from. */}
              <p className="flex flex-col gap-1">
                <span className={cn("flex items-center gap-1 text-caption font-semibold tracking-[0.08em] uppercase", v.is_current ? "text-primary" : "text-muted-foreground")}>
                  {v.is_current ? <CircleCheck aria-hidden className="size-3.5" /> : null}
                  {v.is_current ? "Current" : "Other"}
                  <span className="sr-only">: </span>
                </span>
                <span className="font-serif text-xl leading-tight font-semibold text-foreground">{v.value_display}</span>
                <span className="text-small text-muted-foreground">
                  <span className="sr-only"> · </span>
                  {sourceText(v)}
                  {" · "}
                  {versionAuthority(v)}
                  {" · "}
                  <time dateTime={v.evidence_time} className="tabular">{formatWhen(v.evidence_time)}</time>
                </span>
              </p>
              {v.sources.flatMap((s) => s.evidence).map((e) => (
                <blockquote key={e.evidence_id} className="flex gap-2 rounded-md border-l-2 border-evidence/50 bg-surface-sunken px-3 py-2 font-serif text-[0.875rem] leading-snug text-foreground">
                  <Quote aria-hidden className="mt-0.5 size-3.5 shrink-0 text-evidence" />
                  <span>&ldquo;{e.quote}&rdquo;</span>
                </blockquote>
              ))}
            </li>
          ))}
        </ul>
        <p className="flex items-start gap-2 text-sm text-foreground">
          <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
          {whyText(card)}
        </p>
        {card.resolutions.length > 0 ? (
          <p className="flex items-center gap-1.5 text-caption text-muted-foreground">
            <SourceIcon type="correction" className="size-3.5" />
            {choiceText(card.resolutions[card.resolutions.length - 1]!.choice)}
            {card.history.length > 0 ? ` · ${card.history.length} earlier ${card.history.length === 1 ? "episode" : "episodes"} kept` : ""}
          </p>
        ) : null}
        </div>
        <div role="group" aria-label={`Your answer for ${title}`} className="flex flex-wrap gap-2 border-t bg-surface-sunken/60 px-5 py-3">
          {card.can_keep && current ? (
            <Button size="sm" variant="primary" disabled={busy} onClick={() => resolve.mutate({ choice: "keep" })}>
              Keep current
            </Button>
          ) : null}
          {card.choosable_version_ids.map((vid) => {
            const v = card.versions.find((x) => x.id === vid);
            return v ? (
              <Button key={vid} size="sm" variant="outline" disabled={busy} onClick={() => resolve.mutate({ choice: "choose", version_id: vid })}>
                Choose {v.value_display}
              </Button>
            ) : null;
          })}
          {!bothWrong ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setBothWrong(true)}>
              Both are wrong…
            </Button>
          ) : null}
          {canUndo(card) ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => undo.mutate()}>
              <Undo2 aria-hidden />
              Undo my correction
            </Button>
          ) : null}
        </div>
        <div className={cn("flex flex-col gap-3", (bothWrong || resolve.isError || undo.isError) && "px-5 pb-5 pt-1")}>
        {bothWrong ? (
          <BothWrong
            busy={busy}
            onSave={(value, note) => resolve.mutate({ choice: "both_wrong", value, note: note || null })}
            onCancel={() => setBothWrong(false)}
          />
        ) : null}
        {resolve.isError || undo.isError ? (
          <p role="alert" className="text-sm text-destructive">{describeError(resolve.error ?? undo.error)}</p>
        ) : null}
        </div>
      </article>
    </li>
  );
}

/** Conflicts (wireframes §12; REQ-4.11-07, REQ-4.19-03): every value with its source,
 * authority, time and evidence, the current selection and its reason; an answer becomes the
 * user's correction, and nothing is overwritten silently. */
export function ConflictsView() {
  const list = useQuery({ queryKey: queryKeys.conflicts, queryFn: fetchConflicts });
  const [done, setDone] = useState<string | null>(null);
  const open = list.data?.cards.filter((c) => c.status === "open") ?? [];
  const resolved = list.data?.cards.filter((c) => c.status === "resolved") ?? [];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={`Conflicts${list.isSuccess ? ` · ${list.data.open_count} open` : ""}`}
        description="Where your sources disagree. Your choice becomes your correction; every value stays in the history."
      />
      <div aria-live="polite">{done ? <p role="status" className="text-sm">{done}</p> : null}</div>
      {list.isPending ? <Skeleton className="h-64 w-full" /> : null}
      {list.isError ? <PanelError error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.isSuccess && open.length === 0 ? (
        <EmptyState compact title={<span className="inline-flex items-center gap-2"><PartyPopper aria-hidden className="size-4 text-state-current" />All clear</span>} description="No open conflicts." />
      ) : null}
      {open.length > 0 ? (
        <ul className="flex flex-col gap-4" aria-label="Open conflicts">
          {open.map((card) => (
            <ConflictCard key={card.id} card={card} onDone={setDone} />
          ))}
        </ul>
      ) : null}
      {resolved.length > 0 ? (
        <details className="group flex flex-col gap-4">
          <summary className="flex w-fit cursor-pointer list-none items-center gap-2 rounded-md px-2 py-1 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground [&::-webkit-details-marker]:hidden">
            <span aria-hidden className="transition-transform group-open:rotate-90">▸</span>
            Resolved ({resolved.length})
          </summary>
          <ul className="mt-4 flex flex-col gap-4" aria-label="Resolved conflicts">
            {resolved.map((card) => (
              <ConflictCard key={card.id} card={card} onDone={setDone} />
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}
