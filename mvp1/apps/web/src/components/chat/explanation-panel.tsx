"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, ChevronDown, ChevronRight, Info, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";

import { type EvidenceTarget, keepFocusInside, SHEET_CLASSES } from "@/components/chat/evidence-drawer";
import { Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiError, describeError } from "@/lib/api";
import {
  blockedText,
  disclosureText,
  evidenceLine,
  type Explanation,
  fetchExplanation,
  fetchWhyNot,
  type GraphPath,
  relationText,
  retrieversText,
  whyNotText,
  whyNotTitle,
} from "@/lib/explanation";

type Open = (target: EvidenceTarget) => void;

/** ⟦E1⟧ as a button that opens the evidence inspector. */
function Cite({ label, kind, refId, onOpen }: { label: string; kind: EvidenceTarget["kind"]; refId: string; onOpen: Open }) {
  return (
    <button
      type="button"
      className="inline-flex h-5 min-w-5 items-center justify-center rounded-[5px] border border-evidence/30 bg-evidence-soft px-1 text-[0.6875rem] font-semibold leading-none text-evidence transition-colors hover:border-evidence hover:bg-evidence hover:text-card focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
      aria-label={`Evidence ${label}: open it`}
      onClick={() => onOpen({ kind, ref: refId, label: `Evidence ${label}` })}
    >
      {label}
    </button>
  );
}

function Entity({ name }: { name: string }) {
  return <span className="rounded-full border bg-card px-2.5 py-0.5 font-medium text-foreground shadow-xs">{name}</span>;
}

/** A graph path as a chain of entity pills, each edge with its relation and its own citation. */
function Path({ path, onOpen }: { path: GraphPath; onOpen: Open }) {
  return (
    <li className="flex flex-col gap-2 rounded-lg border bg-surface-sunken p-3 text-sm">
      {path.steps.map((step, index) => (
        <p key={index} className="flex flex-wrap items-center gap-1.5">
          <Entity name={step.source.name} />
          <span aria-hidden className="text-muted-foreground">—</span>
          <span className="text-small text-muted-foreground italic">{relationText(step.rel)}</span>
          <ArrowRight aria-hidden className="size-3.5 text-muted-foreground" />
          <Entity name={step.target.name} />
          <span className="sr-only">, cited by</span>
          {step.citations.map((c) => (
            <Cite key={`${c.kind}:${c.ref}`} label={c.label ?? "source"} kind={c.kind} refId={c.ref} onOpen={onOpen} />
          ))}
        </p>
      ))}
    </li>
  );
}

/** "▸ Why not …?": only a recorded runner-up or earlier version, fetched when opened. */
function WhyNotItem({ link, onOpen }: { link: Explanation["why_not"][number]; onOpen: Open }) {
  const [open, setOpen] = useState(false);
  const region = useId();
  const whyNot = useQuery({
    queryKey: ["why-not", link.kind, link.ref],
    queryFn: () => fetchWhyNot(link.kind, link.ref),
    enabled: open,
    gcTime: 0,
    staleTime: 0,
    retry: false,
  });
  const first = whyNot.data?.alternatives[0];
  return (
    <li className="flex flex-col gap-1">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={region}
        className="flex w-fit items-center gap-1 text-sm font-medium underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-ring"
        onClick={() => setOpen((value) => !value)}
      >
        {open ? <ChevronDown aria-hidden className="size-4" /> : <ChevronRight aria-hidden className="size-4" />}
        {first ? whyNotTitle(first) : `Why not something else? (${link.label})`}
      </button>
      <div id={region} hidden={!open} className="flex flex-col gap-2 pl-5 text-sm">
        {open && whyNot.isPending ? <Pending label="Loading what was recorded" /> : null}
        {whyNot.error instanceof ApiError && whyNot.error.status === 404 ? (
          <p role="status">Nothing was recorded instead of this evidence.</p>
        ) : whyNot.isError ? (
          <p role="alert" className="text-destructive">
            {describeError(whyNot.error)}
          </p>
        ) : null}
        {whyNot.data?.alternatives.map((alternative) => (
          <div key={alternative.ref} className="flex flex-col gap-1">
            <p>{whyNotText(alternative)}</p>
            {alternative.sources?.length ? (
              <p className="flex flex-wrap items-center gap-1 text-muted-foreground">
                Sources:
                {alternative.sources.map((s) => (
                  <Cite key={s.ref} label={`${s.title} v${s.version_no}`} kind="chunk" refId={s.ref} onOpen={onOpen} />
                ))}
              </p>
            ) : alternative.kind === "chunk" ? (
              <p className="flex flex-wrap items-center gap-1 text-muted-foreground">
                Source:
                <Cite label={`${alternative.title ?? "document"} v${alternative.version_no}`} kind="chunk" refId={alternative.ref} onOpen={onOpen} />
              </p>
            ) : null}
          </div>
        ))}
      </div>
    </li>
  );
}

function Body({ explanation, onOpen }: { explanation: Explanation; onOpen: Open }) {
  const graphDown = explanation.flags.includes("graph_unavailable");
  const blocked = blockedText(explanation.blocked);
  return (
    <div className="flex flex-col gap-5">
      {explanation.disclosures.length ? (
        <ul aria-label="What this answer discloses" className="flex flex-col gap-1 rounded-lg border border-state-possible/30 bg-state-possible-soft p-3 text-sm text-foreground">
          {explanation.disclosures.map((d) => (
            <li key={d}>{disclosureText(d)}</li>
          ))}
          {blocked ? <li className="text-muted-foreground">Not used: {blocked}.</li> : null}
        </ul>
      ) : null}
      <section aria-labelledby="why-evidence" className="flex flex-col gap-2">
        <h3 id="why-evidence" className="text-caption font-semibold tracking-wide text-muted-foreground uppercase">
          Evidence used
        </h3>
        {explanation.evidence.length === 0 ? <p className="text-sm text-muted-foreground">No evidence is available for this answer.</p> : null}
        <ul className="flex flex-col gap-2">
          {explanation.evidence.map((item) => (
            <li key={item.label} className="flex flex-col gap-1 rounded-lg border bg-card p-3 text-sm shadow-xs">
              <p className="flex flex-wrap items-center gap-2">
                <Cite label={item.label} kind={item.kind} refId={item.ref} onOpen={onOpen} />
                <span>{evidenceLine(item)}</span>
                {item.cited ? <Badge tone="good">Cited</Badge> : null}
              </p>
              {item.warning === "injection_flagged" ? (
                <p className="flex items-center gap-1 pl-7 text-state-possible">
                  <AlertTriangle aria-hidden className="size-4" />
                  Flagged: contains instructions; not used as the only support.
                </p>
              ) : null}
              {item.untrusted && item.warning !== "injection_flagged" ? (
                <p className="pl-7 text-muted-foreground">Email content: treated as untrusted text.</p>
              ) : null}
            </li>
          ))}
        </ul>
        {explanation.withheld > 0 ? (
          <p className="text-xs text-muted-foreground">
            {explanation.withheld} {explanation.withheld === 1 ? "item is" : "items are"} no longer available and not shown.
          </p>
        ) : null}
      </section>
      {explanation.paths.length ? (
        <section aria-labelledby="why-paths" className="flex flex-col gap-2">
          <h3 id="why-paths" className="text-caption font-semibold tracking-wide text-muted-foreground uppercase">
            How the pieces connect
          </h3>
          <ul className="flex flex-col gap-2">
            {explanation.paths.map((path, index) => (
              <Path key={index} path={path} onOpen={onOpen} />
            ))}
          </ul>
        </section>
      ) : null}
      <section aria-labelledby="why-retrievers" className="flex flex-col gap-1 rounded-lg bg-surface-sunken p-3 text-sm">
        <h3 id="why-retrievers" className="sr-only">
          Retrievers
        </h3>
        <p className="flex items-center gap-1.5"><Info aria-hidden className="size-4 shrink-0 text-muted-foreground" />Retrievers: {retrieversText(explanation.retrievers) || "none"}</p>
        {graphDown ? <p className="pl-5.5 text-muted-foreground">(graph unavailable: answered from PostgreSQL paths)</p> : null}
      </section>
      {explanation.why_not.length ? (
        <section aria-label="Why not" className="flex flex-col gap-2 border-t pt-4">
          <ul className="flex flex-col gap-2">
            {explanation.why_not.map((link) => (
              <WhyNotItem key={`${link.kind}:${link.ref}`} link={link} onOpen={onOpen} />
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

/**
 * Why this answer (wireframe §15): the evidence used, the graph paths with a citation on every
 * edge, the retrievers and Why-not. Fetched when opened and never cached; everything shown is
 * recorded data, never model text.
 */
export function ExplanationPanel({
  messageId,
  onClose,
  onOpenEvidence,
}: {
  messageId: string | null;
  onClose: () => void;
  onOpenEvidence: Open;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const explanation = useQuery({
    queryKey: ["explanation", messageId],
    queryFn: () => fetchExplanation(messageId!),
    enabled: messageId !== null,
    gcTime: 0,
    staleTime: 0,
    retry: false,
  });

  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (messageId && !node.open) node.showModal?.();
    if (!messageId && node.open) node.close();
  }, [messageId]);

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onKeyDown={(event) => keepFocusInside(event, dialog.current)}
      aria-labelledby="why-title"
      className={SHEET_CLASSES}
    >
      {messageId ? (
        <div className="flex h-full animate-slide-in-right flex-col gap-5 overflow-auto p-6">
          <div className="flex items-start justify-between gap-4">
            <div className="flex flex-col gap-0.5">
              <span className="text-caption font-medium tracking-wide text-primary uppercase">Explanation</span>
              <h2 id="why-title" className="font-serif text-h3 text-foreground">
                Why this answer
              </h2>
            </div>
            <Button variant="ghost" size="icon" aria-label="Close explanation" onClick={onClose}>
              <X aria-hidden />
            </Button>
          </div>
          {explanation.isPending ? <Pending label="Loading the explanation" /> : null}
          {explanation.isError ? (
            <p role="alert" className="text-sm text-destructive">
              {describeError(explanation.error)}
            </p>
          ) : null}
          {explanation.isSuccess ? <Body explanation={explanation.data} onOpen={onOpenEvidence} /> : null}
        </div>
      ) : null}
    </dialog>
  );
}
