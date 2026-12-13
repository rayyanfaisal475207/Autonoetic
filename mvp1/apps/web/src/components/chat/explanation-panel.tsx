"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ChevronDown, ChevronRight, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";

import type { EvidenceTarget } from "@/components/chat/evidence-drawer";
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

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function keepFocusInside(event: React.KeyboardEvent, node: HTMLElement | null) {
  if (event.key !== "Tab" || !node) return;
  const items = Array.from(node.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.getClientRects().length > 0);
  if (items.length === 0) return;
  const first = items[0]!;
  const last = items[items.length - 1]!;
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

/** ⟦E1⟧ as a button that opens the evidence inspector. */
function Cite({ label, kind, refId, onOpen }: { label: string; kind: EvidenceTarget["kind"]; refId: string; onOpen: Open }) {
  return (
    <button
      type="button"
      className="rounded border px-1 text-xs font-medium underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-ring"
      aria-label={`Evidence ${label}: open it`}
      onClick={() => onOpen({ kind, ref: refId, label: `Evidence ${label}` })}
    >
      {label}
    </button>
  );
}

function Path({ path, onOpen }: { path: GraphPath; onOpen: Open }) {
  return (
    <li className="flex flex-col gap-1 rounded-md border p-2 text-sm">
      {path.steps.map((step, index) => (
        <p key={index} className="flex flex-wrap items-center gap-1">
          <span className="font-medium">{step.source.name}</span>
          <span aria-hidden>—</span>
          <span className="text-muted-foreground">{relationText(step.rel)}</span>
          <span aria-hidden>→</span>
          <span className="font-medium">{step.target.name}</span>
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
        <ul aria-label="What this answer discloses" className="flex flex-col gap-1 rounded-md border border-dashed p-3 text-sm">
          {explanation.disclosures.map((d) => (
            <li key={d}>{disclosureText(d)}</li>
          ))}
          {blocked ? <li className="text-muted-foreground">Not used: {blocked}.</li> : null}
        </ul>
      ) : null}
      <section aria-labelledby="why-evidence" className="flex flex-col gap-2">
        <h3 id="why-evidence" className="text-sm font-semibold">
          Evidence used
        </h3>
        {explanation.evidence.length === 0 ? <p className="text-sm text-muted-foreground">No evidence is available for this answer.</p> : null}
        <ul className="flex flex-col gap-2">
          {explanation.evidence.map((item) => (
            <li key={item.label} className="flex flex-col gap-1 text-sm">
              <p className="flex flex-wrap items-center gap-2">
                <Cite label={item.label} kind={item.kind} refId={item.ref} onOpen={onOpen} />
                <span>{evidenceLine(item)}</span>
                {item.cited ? <Badge tone="good">Cited</Badge> : null}
              </p>
              {item.warning === "injection_flagged" ? (
                <p className="flex items-center gap-1 pl-8 text-warning">
                  <AlertTriangle aria-hidden className="size-4" />
                  Flagged: contains instructions; not used as the only support.
                </p>
              ) : null}
              {item.untrusted && item.warning !== "injection_flagged" ? (
                <p className="pl-8 text-muted-foreground">Email content: treated as untrusted text.</p>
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
          <h3 id="why-paths" className="text-sm font-semibold">
            How the pieces connect
          </h3>
          <ul className="flex flex-col gap-2">
            {explanation.paths.map((path, index) => (
              <Path key={index} path={path} onOpen={onOpen} />
            ))}
          </ul>
        </section>
      ) : null}
      <section aria-labelledby="why-retrievers" className="flex flex-col gap-1 text-sm">
        <h3 id="why-retrievers" className="sr-only">
          Retrievers
        </h3>
        <p>Retrievers: {retrieversText(explanation.retrievers) || "none"}</p>
        {graphDown ? <p className="text-muted-foreground">(graph unavailable: answered from PostgreSQL paths)</p> : null}
      </section>
      {explanation.why_not.length ? (
        <section aria-label="Why not" className="flex flex-col gap-2">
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
      className="m-0 ml-auto h-full max-h-none w-full max-w-xl bg-background p-0 text-foreground backdrop:bg-black/40"
    >
      {messageId ? (
        <div className="flex h-full flex-col gap-4 overflow-auto p-6">
          <div className="flex items-start justify-between gap-4">
            <h2 id="why-title" className="text-lg font-semibold">
              Why this answer
            </h2>
            <Button variant="ghost" size="sm" aria-label="Close explanation" onClick={onClose}>
              <X aria-hidden className="size-4" />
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
