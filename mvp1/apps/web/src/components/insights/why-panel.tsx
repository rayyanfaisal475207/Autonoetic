"use client";

import { Info } from "lucide-react";
import { useState } from "react";

import type { EvidenceTarget } from "@/components/chat/evidence-drawer";
import { CitationChip } from "@/components/memory-ui/citation-chip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogTitle, SheetContent } from "@/components/ui/dialog";
import type { Suggestion } from "@/lib/api";
import { formatWhen, infoTypeLabel } from "@/lib/memory";
import { bandBadge } from "@/lib/notifications";
import { RULE_TEXT } from "@/lib/suggestions";

/** A stored score component (0–1) in words: never a bare number (wireframe §23, proposed). */
export function strength(value: number): string {
  if (value >= 0.75) return "strong";
  if (value >= 0.5) return "medium";
  return "weak";
}

const FACTOR_TEXT: Record<string, string> = {
  evidence: "evidence",
  context: "context",
  relevance: "relevance",
  usefulness: "usefulness",
  actionability: "a clear next step",
  urgency: "urgency",
  impact: "impact",
};

/**
 * "Why you see this" (wireframe §23 `SuggestionWhyPanel`; REQ-4.10-04, REQ-4.15-01, -05, -09): the
 * need, the band, the stored components with the evidence behind each and its information type,
 * the timing, and the runner-up it was chosen over. Everything comes from what was recorded.
 */
export function WhyPanel({ suggestion, onEvidence }: { suggestion: Suggestion; onEvidence: (target: EvidenceTarget) => void }) {
  const [open, setOpen] = useState(false);
  const why = suggestion.why;
  const band = bandBadge(suggestion.delivery_band ?? why.delivery_band);
  const components = [...why.components].sort((a, b) => b.contribution - a.contribution);
  return (
    <>
      <Button size="sm" variant="ghost" onClick={() => setOpen(true)} aria-haspopup="dialog">
        <Info aria-hidden />
        Why you see this
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <SheetContent>
          <DialogTitle>Why you see this</DialogTitle>
          <DialogDescription>
            {RULE_TEXT[suggestion.rule]} · valid until {formatWhen(suggestion.due_at)}
          </DialogDescription>
          <div className="flex flex-col gap-4 text-sm">
            <p className="flex flex-wrap items-center gap-2">
              {band ? <Badge tone={band.tone}>{band.text}</Badge> : null}
              {band ? <span>because of what it rests on:</span> : <span>What it rests on:</span>}
            </p>
            <table className="w-full text-left">
              <caption className="sr-only">What the suggestion rests on</caption>
              <tbody>
                {components.map((c) => (
                  <tr key={c.name} className="border-t align-top">
                    <th scope="row" className="py-1.5 pr-3 font-medium">
                      {c.label}
                    </th>
                    <td className="py-1.5">
                      <span>{strength(c.value)}</span>
                      {c.evidence.length > 0 ? (
                        <span className="ml-2 inline-flex flex-wrap gap-1">
                          {c.evidence.map((e, i) => {
                            const info = infoTypeLabel(e.info_type);
                            return (
                              <CitationChip
                                key={`${e.evidence_kind}-${e.evidence_ref}`}
                                label={i + 1}
                                sourceType={e.evidence_kind === "calendar_event" ? "calendar" : null}
                                aria-label={`${c.label} evidence ${i + 1}: ${e.label}${info ? `, ${info.label}` : ""}`}
                                onClick={() => {
                                  setOpen(false);
                                  onEvidence({ kind: e.evidence_kind, ref: e.evidence_ref, label: `${c.label} evidence ${i + 1}` });
                                }}
                              />
                            );
                          })}
                        </span>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {why.timing_confidence != null ? (
              <p>
                <span className="font-medium">Timing:</span> {strength(why.timing_confidence)} confidence that now is a good time.{" "}
                {suggestion.why_now}
              </p>
            ) : (
              <p>
                <span className="font-medium">Timing:</span> {suggestion.why_now}
              </p>
            )}
            {suggestion.why_not ? (
              <details>
                <summary className="w-fit cursor-pointer font-medium text-primary">Why not something else?</summary>
                <p className="mt-1">
                  {suggestion.why_not.title ? `“${suggestion.why_not.title}”` : "Another option"} ranked lower on{" "}
                  {suggestion.why_not.losing_factors.map((f) => FACTOR_TEXT[f.factor] ?? f.factor.replaceAll("_", " ")).join(", ")}.
                </p>
              </details>
            ) : null}
          </div>
        </SheetContent>
      </Dialog>
    </>
  );
}
