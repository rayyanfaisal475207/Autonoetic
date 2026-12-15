"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useId, useState } from "react";

import { PrepareMe } from "@/components/briefs/prepare-me";
import { EvidenceDrawer, type EvidenceTarget } from "@/components/chat/evidence-drawer";
import { PanelError, Pending } from "@/components/panel-state";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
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
    <span className="ml-1 inline-flex flex-wrap gap-1 align-baseline">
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
            className="rounded border px-1 text-xs font-medium text-primary underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            {`⟦${n}${c?.history ? " earlier" : ""}⟧`}
          </button>
        );
      })}
    </span>
  );
}

function Section({ title, children, empty }: { title: string; children: ReactNode; empty?: boolean }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-1">
      <h2 id={id} className="text-base font-semibold">
        {title}
      </h2>
      {empty ? <p className="text-sm text-muted-foreground">Nothing found in your sources.</p> : children}
    </section>
  );
}

function Body({ out, chips, timeZone }: { out: BriefOut; chips: Chips; timeZone?: string }) {
  const b = out.brief;
  const names = new Map((b.participants ?? []).map((p) => [p.entity_id, p.display_name]));
  return (
    <div className="flex flex-col gap-4">
      <Section title="Purpose" empty={!b.meeting_purpose}>
        <p className="text-sm">
          {b.meeting_purpose?.text}
          <Cites ids={b.meeting_purpose?.evidence_ids} chips={chips} />
        </p>
      </Section>
      <Section title="Participants" empty={(b.participants ?? []).length === 0}>
        <ul className="flex flex-col gap-1 text-sm">
          {(b.participants ?? []).map((p) => (
            <li key={p.entity_id}>
              <span className="font-medium">{p.display_name}</span>
              {p.role_context ? ` — ${p.role_context}` : ""}
              <Cites ids={p.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Project state" empty={!b.project_state}>
        <p className="text-sm">
          {b.project_state?.summary}
          <Cites ids={b.project_state?.evidence_ids} chips={chips} />
        </p>
        {(b.project_state?.milestones ?? []).length > 0 ? (
          <ul className="flex flex-col gap-1 text-sm">
            {b.project_state!.milestones!.map((m) => (
              <li key={`${m.title}-${m.due ?? ""}`}>
                {m.title}
                {m.due ? `, ${dueText(m.due, timeZone)}` : ""}
                <Cites ids={m.evidence_ids} chips={chips} />
              </li>
            ))}
          </ul>
        ) : null}
      </Section>
      <Section title={`Changes since ${dueText(out.window_start.slice(0, 10))}`} empty={(b.changes_since_last ?? []).length === 0}>
        <ul className="flex flex-col gap-1 text-sm">
          {(b.changes_since_last ?? []).map((c) => (
            <li key={c.after_version_id}>
              {c.description}
              <Cites ids={c.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Commitments" empty={(b.commitments ?? []).length === 0}>
        <ul className="flex flex-col gap-1 text-sm">
          {(b.commitments ?? []).map((c, i) => {
            const owner = c.uncertain || !c.owner_entity_id ? null : names.get(c.owner_entity_id);
            return (
              <li key={c.commitment_id ?? i} className="flex flex-wrap items-baseline gap-x-1">
                {c.uncertain || !c.owner_entity_id ? <Badge tone="warning">Owner unclear</Badge> : null}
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
      <Section title="Deadlines" empty={(b.deadlines ?? []).length === 0}>
        <ul className="flex flex-col gap-1 text-sm">
          {(b.deadlines ?? []).map((d) => (
            <li key={`${d.subject}-${d.due}`}>
              {d.subject}: {dueText(d.due, timeZone)}
              <Cites ids={d.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Documents to review" empty={(b.documents_to_review ?? []).length === 0}>
        <ul className="flex flex-col gap-1 text-sm">
          {(b.documents_to_review ?? []).map((d) => (
            <li key={d.document_version_id}>
              {d.why}
              <Cites ids={d.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Talking points" empty={(b.talking_points ?? []).length === 0}>
        <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">
          {(b.talking_points ?? []).map((t) => (
            <li key={t.text}>
              {t.text}
              <Cites ids={t.evidence_ids} chips={chips} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Questions" empty={(b.questions ?? []).length === 0}>
        <ul className="flex flex-col gap-1 text-sm">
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
        <Section title="In short">
          <p className="text-sm">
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
    <section aria-labelledby="not-used-title" className="flex flex-col gap-1 rounded-md border p-4">
      <h2 id="not-used-title" className="text-base font-semibold">
        Not used in this brief
      </h2>
      {missing.length === 0 ? (
        <p className="text-sm text-muted-foreground">Every source you allowed for meeting preparation was considered.</p>
      ) : (
        <ul className="flex flex-col gap-1 text-sm">
          {missing.map((m) => (
            <li key={`${m.source_type}-${m.reason}-${m.detail ?? ""}`}>{missingText(m)}</li>
          ))}
        </ul>
      )}
      <p className="text-sm">
        <Link href="/connections" className="underline underline-offset-4">
          Manage connections
        </Link>
        {" · "}
        <Link href="/sources" className="underline underline-offset-4">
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
    <section aria-labelledby="feedback-title" className="flex flex-col gap-3 border-t pt-4">
      <h2 id="feedback-title" className="text-base font-semibold">
        Was this brief useful?
      </h2>
      <div role="group" aria-label="Was each section useful?" className="flex flex-wrap gap-x-4 gap-y-2">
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
          <legend className="text-sm font-medium">Were the citations relevant?</legend>
          <ul className="flex flex-col gap-1 text-sm">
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
                <li key={evidenceId} className="flex flex-wrap items-center gap-2">
                  <span>{`⟦${n}⟧ ${label}`}</span>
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
          <textarea
            id={noteId}
            value={note}
            maxLength={1000}
            onChange={(e) => setNote(e.target.value)}
            className="min-h-20 rounded-md border bg-background p-2 text-sm"
          />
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
    <div className="flex items-center gap-2 text-sm">
      <Label htmlFor={id}>{label}</Label>
      <select
        id={id}
        value={value ?? ""}
        disabled={disabled}
        onChange={(e) => e.target.value && onChange(Number(e.target.value))}
        className="h-8 rounded-md border bg-background px-2"
      >
        <option value="">Rate 1–5</option>
        {[1, 2, 3, 4, 5].map((n) => (
          <option key={n} value={n}>
            {n}
          </option>
        ))}
      </select>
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
          <Link href="/briefs" className="w-fit text-sm underline underline-offset-4">
            Briefs
          </Link>
          <h1 className="text-2xl font-semibold tracking-tight">Brief not found</h1>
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
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <Link href="/briefs" className="w-fit text-sm underline underline-offset-4">
          Briefs
        </Link>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-2xl font-semibold tracking-tight">
            {["Brief", out.title, when].filter(Boolean).join(" · ")}
          </h1>
          <Badge tone={b.status === "outdated" ? "warning" : "neutral"}>{STATUS_TEXT[b.status ?? "generated"]}</Badge>
        </div>
        <p className="text-xs text-muted-foreground">
          Prepared {whenText(b.generated_at, timeZone)}. Every item links to the source it came from.
        </p>
      </div>
      {b.status === "outdated" ? (
        <Alert variant="warning">
          <AlertTitle>{outdatedText(out.outdated_reason)}</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-3">
            {out.replaced_by ? (
              <Link href={`/briefs/${out.replaced_by}`} className="underline underline-offset-4">
                Open the newer brief
              </Link>
            ) : (
              regenerate
            )}
          </AlertDescription>
        </Alert>
      ) : null}
      {notice ? (
        <p role="note" className="rounded-md border border-dashed p-3 text-sm">
          {notice}
        </p>
      ) : null}
      <Body out={out} chips={chips} timeZone={timeZone} />
      <NotUsed out={out} />
      <Feedback out={out} chips={chips} />
      {b.status !== "outdated" ? <div>{regenerate}</div> : null}
      <EvidenceDrawer target={target} onClose={() => setTarget(null)} />
    </div>
  );
}
