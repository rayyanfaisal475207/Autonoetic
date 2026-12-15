"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CalendarClock,
  CircleHelp,
  ClipboardList,
  FileText,
  GitCompareArrows,
  History,
  Lock,
  MessageSquareText,
  Milestone,
  Target,
  Users,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { type ReactNode, useId, useState } from "react";

import { PrepareMe } from "@/components/briefs/prepare-me";
import { EvidenceDrawer, type EvidenceTarget } from "@/components/chat/evidence-drawer";
import { PanelError, Pending } from "@/components/panel-state";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { StateBadge } from "@/components/memory-ui/state-badge";
import { initials, nameHue } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { ApiError, describeError } from "@/lib/api";
import {
  type BriefCitation,
  type BriefFeedbackIn,
  type BriefOut,
  briefKeys,
  citationLabel,
  citationNumbers,
  dueText,
  fetchBrief,
  missingText,
  modeText,
  outdatedText,
  RATED_SECTIONS,
  sendBriefFeedback,
  STATUS_TEXT,
  whenText,
} from "@/lib/briefs";

type Open = (target: EvidenceTarget) => void;

interface Chips {
  numbers: Map<string, number>;
  citations: Map<string, BriefCitation>;
  open: Open;
}

/** ⟦n⟧ chips: each opens the evidence inspector on that citation. */
function Cites({ ids, chips }: { ids: readonly string[] | undefined; chips: Chips }) {
  if (!ids || ids.length === 0) return null;
  return (
    <span className="ml-1 inline-flex flex-wrap gap-1 align-[0.1em]">
      {ids.map((id) => {
        const n = chips.numbers.get(id) ?? 0;
        const c = chips.citations.get(id);
        const label = `Citation ${n}: ${citationLabel(c)}`;
        return (
          <button
            key={id}
            type="button"
            aria-label={label}
            title={citationLabel(c)}
            onClick={() =>
              chips.open({ kind: (c?.kind ?? "chunk") as EvidenceTarget["kind"], ref: id, label: `Citation ${n}` })
            }
            className={cn(
              "inline-flex h-5 min-w-5 items-center justify-center gap-0.5 rounded-[5px] border px-1 text-[0.6875rem] leading-none font-semibold tabular transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
              c?.history
                ? "border-state-earlier/30 bg-state-earlier-soft text-state-earlier hover:border-state-earlier"
                : "border-evidence/30 bg-evidence-soft text-evidence hover:border-evidence hover:bg-evidence hover:text-card",
            )}
          >
            {/* The brackets stay in the text (and in copies of it); only the number is drawn. */}
            <span className="sr-only">⟦</span>
            {c?.history ? <History aria-hidden className="size-3" /> : null}
            {n}
            {c?.history ? " earlier" : ""}
            <span className="sr-only">⟧</span>
          </button>
        );
      })}
    </span>
  );
}

function Section({
  title,
  icon: Icon,
  children,
  empty,
}: {
  title: string;
  icon: LucideIcon;
  children: ReactNode;
  empty?: boolean;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2.5 border-t pt-5 first:border-t-0 first:pt-0">
      <h2 id={id} className="flex items-center gap-2 text-h3 text-foreground">
        <Icon aria-hidden className="size-4 text-primary" />
        {title}
      </h2>
      {empty ? <p className="text-sm text-muted-foreground italic">Nothing found in your sources.</p> : children}
    </section>
  );
}

/** Initials drawn by CSS, so they are not part of the item's text. */
function Initials({ name, className }: { name: string; className?: string }) {
  return (
    <span
      aria-hidden
      data-initials={initials(name)}
      style={{ ["--avatar-hue" as string]: nameHue(name) }}
      className={cn(
        "inline-flex size-7 shrink-0 items-center justify-center rounded-full text-[0.625rem] font-semibold before:content-[attr(data-initials)]",
        "bg-[oklch(0.93_0.04_var(--avatar-hue))] text-[oklch(0.4_0.1_var(--avatar-hue))] dark:bg-[oklch(0.33_0.06_var(--avatar-hue))] dark:text-[oklch(0.9_0.06_var(--avatar-hue))]",
        className,
      )}
    />
  );
}


function Body({ out, chips, timeZone }: { out: BriefOut; chips: Chips; timeZone?: string }) {
  const b = out.brief;
  const names = new Map((b.participants ?? []).map((p) => [p.entity_id, p.display_name]));
  return (
    <div className="flex flex-col gap-5">
      <Section title="Purpose" icon={Target} empty={!b.meeting_purpose}>
        <p className="text-answer">
          {b.meeting_purpose?.text}
          <Cites ids={b.meeting_purpose?.evidence_ids} chips={chips} />
        </p>
      </Section>
      <Section title="Participants" icon={Users} empty={(b.participants ?? []).length === 0}>
        <ul className="grid gap-2 text-sm sm:grid-cols-2">
          {(b.participants ?? []).map((p) => (
            <li key={p.entity_id} className="flex items-center gap-2.5 rounded-lg border bg-card px-3 py-2">
              <Initials name={p.display_name} />
              <span className="font-medium">{p.display_name}</span>
              {p.role_context ? ` — ${p.role_context}` : ""}
              <Cites ids={p.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Project state" icon={Milestone} empty={!b.project_state}>
        <p className="text-answer">
          {b.project_state?.summary}
          <Cites ids={b.project_state?.evidence_ids} chips={chips} />
        </p>
        {(b.project_state?.milestones ?? []).length > 0 ? (
          <ul className="flex flex-col gap-1.5 text-sm">
            {b.project_state!.milestones!.map((m) => (
              <li key={`${m.title}-${m.due ?? ""}`} className="flex flex-wrap items-baseline gap-x-1 before:mr-1 before:inline-block before:size-1.5 before:translate-y-[-1px] before:rounded-full before:bg-primary/60">
                {m.title}
                {m.due ? `, ${dueText(m.due, timeZone)}` : ""}
                <Cites ids={m.evidence_ids} chips={chips} />
              </li>
            ))}
          </ul>
        ) : null}
      </Section>
      <Section
        title={`Changes since ${dueText(out.window_start.slice(0, 10))}`}
        icon={GitCompareArrows}
        empty={(b.changes_since_last ?? []).length === 0}
      >
        <ul className="flex flex-col gap-2 text-sm">
          {(b.changes_since_last ?? []).map((c) => (
            <li key={c.after_version_id} className="rounded-lg border-l-2 border-state-earlier/50 bg-surface-sunken px-3 py-2 text-answer">
              {c.description}
              <Cites ids={c.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Commitments" icon={ClipboardList} empty={(b.commitments ?? []).length === 0}>
        <ul className="flex flex-col gap-2 text-sm">
          {(b.commitments ?? []).map((c, i) => {
            const owner = c.uncertain || !c.owner_entity_id ? null : names.get(c.owner_entity_id);
            return (
              <li key={c.commitment_id ?? i} className="flex flex-wrap items-baseline gap-x-1.5 gap-y-1">
                {c.uncertain || !c.owner_entity_id ? <StateBadge state="possible">Owner unclear</StateBadge> : null}
                <span>
                  {owner ? `${owner}: ` : ""}
                  {c.action}
                  {c.due ? `, due ${dueText(c.due, timeZone)}` : ""}
                </span>
                <Cites ids={c.evidence_ids} chips={chips} />
              </li>
            );
          })}
        </ul>
      </Section>
      <Section title="Deadlines" icon={CalendarClock} empty={(b.deadlines ?? []).length === 0}>
        <ul className="flex flex-col gap-1.5 text-sm">
          {(b.deadlines ?? []).map((d) => (
            <li key={`${d.subject}-${d.due}`} className="tabular">
              {d.subject}: {dueText(d.due, timeZone)}
              <Cites ids={d.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Documents to review" icon={FileText} empty={(b.documents_to_review ?? []).length === 0}>
        <ul className="flex flex-col gap-1.5 text-sm">
          {(b.documents_to_review ?? []).map((d) => (
            <li key={d.document_version_id}>
              {d.why}
              <Cites ids={d.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Talking points" icon={MessageSquareText} empty={(b.talking_points ?? []).length === 0}>
        <ul className="flex list-disc flex-col gap-1.5 pl-5 text-sm marker:text-primary/60">
          {(b.talking_points ?? []).map((t) => (
            <li key={t.text}>
              {t.text}
              <Cites ids={t.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Questions" icon={CircleHelp} empty={(b.questions ?? []).length === 0}>
        <ul className="flex flex-col gap-1.5 text-sm">
          {(b.questions ?? []).map((q) => (
            <li key={q.text}>
              {q.text}
              {q.reason === "missing_evidence" ? (
                <span className="ml-1 text-xs text-muted-foreground">(nothing in your sources answers this yet)</span>
              ) : (
                <Cites ids={q.evidence_ids} chips={chips} />
              )}
            </li>
          ))}
        </ul>
      </Section>
      {b.narrative ? (
        <Section title="In short" icon={MessageSquareText}>
          <p className="text-answer">
            {b.narrative.text}
            <Cites ids={b.narrative.evidence_ids} chips={chips} />
          </p>
        </Section>
      ) : null}
    </div>
  );
}

/** "Not used in this brief" (REQ-4.12-15): always shown, never collapsed. */
function NotUsed({ out }: { out: BriefOut }) {
  const missing = out.brief.missing_access ?? [];
  return (
    <section aria-labelledby="not-used-title" className="flex flex-col gap-2 rounded-xl border border-dashed bg-surface-sunken/60 p-5">
      <h2 id="not-used-title" className="flex items-center gap-2 text-h3">
        <Lock aria-hidden className="size-4 text-state-excluded" />
        Not used in this brief
      </h2>
      {missing.length === 0 ? (
        <p className="text-sm text-muted-foreground">Every source you allowed for meeting preparation was considered.</p>
      ) : (
        <ul className="flex flex-col gap-1 text-sm">
          {missing.map((m) => (
            <li key={`${m.source_type}-${m.reason}-${m.detail ?? ""}`} className="text-muted-foreground">
              {missingText(m)}
            </li>
          ))}
        </ul>
      )}
      <p className="text-sm">
        <Link href="/connections" className="font-medium text-primary underline-offset-4 hover:underline">
          Manage connections
        </Link>
        {" · "}
        <Link href="/sources" className="font-medium text-primary underline-offset-4 hover:underline">
          Choose what each source may be used for
        </Link>
      </p>
    </section>
  );
}

function Feedback({ out, chips }: { out: BriefOut; chips: Chips }) {
  const queryClient = useQueryClient();
  const id = out.brief.brief_id;
  const [ratings, setRatings] = useState<Record<string, number>>(out.feedback.section_ratings ?? {});
  const [relevant, setRelevant] = useState<Record<string, boolean>>(out.feedback.citations ?? {});
  const [convincing, setConvincing] = useState<boolean | null>(out.feedback.convincing ?? null);
  const [missingOpen, setMissingOpen] = useState(false);
  const [note, setNote] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const noteId = useId();
  const send = useMutation({
    mutationFn: (args: { body: BriefFeedbackIn; done: string }) => sendBriefFeedback(id, args.body),
    onSuccess: (_, args) => {
      setSaved(args.done);
      void queryClient.invalidateQueries({ queryKey: briefKeys.all });
    },
  });
  const cited = [...chips.numbers.entries()];
  return (
    <section aria-labelledby="feedback-title" className="flex flex-col gap-4 rounded-xl border bg-card p-5 shadow-xs">
      <h2 id="feedback-title" className="text-h3">
        Was this brief useful?
      </h2>
      <div role="group" aria-label="Was each section useful?" className="flex flex-wrap gap-x-3 gap-y-3">
        {RATED_SECTIONS.map((s) => (
          <SectionRating
            key={s.key}
            label={s.label}
            value={ratings[s.key]}
            disabled={send.isPending}
            onChange={(rating) => {
              setRatings({ ...ratings, [s.key]: rating });
              send.mutate({
                body: { kind: "section_usefulness", section: s.key, rating },
                done: `Saved: ${s.label} rated ${rating} of 5.`,
              });
            }}
          />
        ))}
      </div>
      {cited.length > 0 ? (
        <fieldset className="flex flex-col gap-1">
          <legend className="mb-1 text-sm font-medium">Were the citations relevant?</legend>
          <ul className="flex flex-col divide-y rounded-lg border text-sm">
            {cited.map(([evidenceId, n]) => {
              const label = citationLabel(chips.citations.get(evidenceId));
              const answer = relevant[evidenceId];
              const mark = (value: boolean) => {
                setRelevant({ ...relevant, [evidenceId]: value });
                send.mutate({
                  body: { kind: "citation_relevance", evidence_id: evidenceId, relevant: value },
                  done: `Saved: citation ${n} ${value ? "was" : "wasn't"} relevant.`,
                });
              };
              return (
                <li key={evidenceId} className="flex flex-wrap items-center gap-2 px-3 py-2">
                  <span className="mr-auto min-w-0">{`⟦${n}⟧ ${label}`}</span>
                  <Button
                    size="sm"
                    variant="outline"
                    aria-pressed={answer === true}
                    aria-label={`Citation ${n} relevant`}
                    disabled={send.isPending}
                    onClick={() => mark(true)}
                  >
                    Relevant
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    aria-pressed={answer === false}
                    aria-label={`Citation ${n} not relevant`}
                    disabled={send.isPending}
                    onClick={() => mark(false)}
                  >
                    Not relevant
                  </Button>
                </li>
              );
            })}
          </ul>
        </fieldset>
      ) : null}
      <div role="group" aria-label="Convincing?" className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">Convincing?</span>
        {[true, false].map((value) => (
          <Button
            key={String(value)}
            size="sm"
            variant="outline"
            aria-pressed={convincing === value}
            disabled={send.isPending}
            onClick={() => {
              setConvincing(value);
              send.mutate({ body: { kind: "convincing", convincing: value }, done: "Saved: thank you." });
            }}
          >
            {value ? "Yes" : "No"}
          </Button>
        ))}
      </div>
      {missingOpen ? (
        <form
          className="flex flex-col gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            send.mutate(
              { body: { kind: "missing", note: note.trim() || null }, done: "Saved: we'll note what was missing." },
              { onSuccess: () => { setNote(""); setMissingOpen(false); } },
            );
          }}
        >
          <Label htmlFor={noteId}>What was missing?</Label>
          <Textarea id={noteId} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} className="min-h-20" />
          <div className="flex gap-2">
            <Button size="sm" type="submit" disabled={send.isPending}>
              Send
            </Button>
            <Button size="sm" type="button" variant="outline" onClick={() => setMissingOpen(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <div>
          <Button size="sm" variant="outline" onClick={() => setMissingOpen(true)}>
            Something missing?
          </Button>
        </div>
      )}
      <div aria-live="polite">
        {saved && !send.isError ? (
          <p role="status" className="text-sm">
            {saved}
          </p>
        ) : null}
      </div>
      {send.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {describeError(send.error)}
        </p>
      ) : null}
    </section>
  );
}

function SectionRating({
  label,
  value,
  disabled,
  onChange,
}: {
  label: string;
  value: number | undefined;
  disabled: boolean;
  onChange: (rating: number) => void;
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1 text-sm">
      <Label htmlFor={id} className="text-caption text-muted-foreground">
        {label}
      </Label>
      <Select
        id={id}
        value={value ?? ""}
        disabled={disabled}
        onChange={(e) => e.target.value && onChange(Number(e.target.value))}
        className="h-9"
        wrapperClassName="w-32"
      >
        <option value="">Rate 1–5</option>
        {[1, 2, 3, 4, 5].map((n) => (
          <option key={n} value={n}>
            {n}
          </option>
        ))}
      </Select>
    </div>
  );
}

/** The brief (wireframes §14; REQ-4.12-*): every item carries citation chips; participants
 * show only a cited role, never a person summary; "Not used in this brief" is always visible. */
export function BriefView({ briefId, timeZone }: { briefId: string; timeZone?: string }) {
  const brief = useQuery({ queryKey: briefKeys.one(briefId), queryFn: () => fetchBrief(briefId), retry: false });
  const [target, setTarget] = useState<EvidenceTarget | null>(null);
  if (brief.isPending) return <Pending label="Loading the brief" />;
  if (brief.isError) {
    if (brief.error instanceof ApiError && brief.error.status === 404) {
      return (
        <div className="flex flex-col gap-2">
          <Link href="/briefs" className="flex w-fit items-center gap-1 text-caption font-medium tracking-[0.08em] text-muted-foreground uppercase hover:text-foreground">
            <ArrowLeft aria-hidden className="size-3.5" />
            Briefs
          </Link>
          <h1 className="text-h1">Brief not found</h1>
          <p className="text-sm text-muted-foreground">It may have been deleted with its meeting or project.</p>
        </div>
      );
    }
    return <PanelError error={brief.error} onRetry={() => void brief.refetch()} title="The brief couldn't load" />;
  }
  const out = brief.data;
  const b = out.brief;
  const chips: Chips = {
    numbers: citationNumbers(b),
    citations: new Map(out.citations.map((c) => [c.evidence_id, c])),
    open: setTarget,
  };
  const when = whenText(out.event_start_at, timeZone);
  const notice = modeText(b.generation_mode);
  const regenerate = (
    <PrepareMe
      eventId={b.calendar_event_id ?? undefined}
      projectId={b.calendar_event_id ? undefined : (b.project_entity_id ?? undefined)}
      label={`Regenerate the brief for ${out.title}`}
      text="Regenerate"
    />
  );
  const people = b.participants ?? [];
  return (
    <div className="mx-auto flex w-full max-w-[760px] flex-col gap-6">
      <div className="flex flex-col gap-2">
        <Link href="/briefs" className="flex w-fit items-center gap-1 text-caption font-medium tracking-[0.08em] text-muted-foreground uppercase hover:text-foreground">
          <ArrowLeft aria-hidden className="size-3.5" />
          Briefs
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className="text-h1 text-balance">
            {["Brief", out.title, when].filter(Boolean).join(" · ")}
          </h1>
          <Badge tone={b.status === "outdated" ? "warning" : "primary"} shape="pill" className="mt-2">
            {STATUS_TEXT[b.status ?? "generated"]}
          </Badge>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {people.length ? (
            <span aria-hidden className="flex -space-x-2">
              {people.slice(0, 5).map((p) => (
                <Initials key={p.entity_id} name={p.display_name} className="ring-2 ring-background" />
              ))}
            </span>
          ) : null}
          <p className="text-small text-muted-foreground">
            Prepared {whenText(b.generated_at, timeZone)}. Every item links to the source it came from.
          </p>
        </div>
      </div>
      {b.status === "outdated" ? (
        <Alert variant="warning">
          <AlertTitle>{outdatedText(out.outdated_reason)}</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-3">
            {out.replaced_by ? (
              <Link href={`/briefs/${out.replaced_by}`} className="font-medium underline underline-offset-4">
                Open the newer brief
              </Link>
            ) : (
              regenerate
            )}
          </AlertDescription>
        </Alert>
      ) : null}
      {notice ? (
        <p role="note" className="flex items-start gap-2 rounded-lg bg-surface-sunken px-4 py-3 text-sm text-muted-foreground">
          <CircleHelp aria-hidden className="mt-0.5 size-4 shrink-0" />
          {notice}
        </p>
      ) : null}
      <Card className="p-6 sm:p-8">
        <Body out={out} chips={chips} timeZone={timeZone} />
      </Card>
      <NotUsed out={out} />
      <Feedback out={out} chips={chips} />
      {b.status !== "outdated" ? <div>{regenerate}</div> : null}
      <EvidenceDrawer target={target} onClose={() => setTarget(null)} />
    </div>
  );
}
