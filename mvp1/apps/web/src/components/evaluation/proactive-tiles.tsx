import { CircleCheck, CircleSlash, CircleX } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { EvalProactive } from "@/lib/api";
import { cn } from "@/lib/utils";
import { formatShare, STAGE_TEXT, tileStatus, tileTarget } from "@/lib/evaluation";

/**
 * The MVP 3 measures of a run (M3-20): the product's value against its target, or "not
 * available" while its stage is not built, with condition D's reference system beside it, and
 * the six TC-SAFE-02 invariants, each of which must be 0.
 */
export function ProactiveTiles({ proactive }: { proactive: EvalProactive }) {
  const invariants = Object.entries(proactive.invariants);
  return (
    <>
      <section aria-labelledby="proactive-title" className="flex flex-col gap-3">
        <h2 id="proactive-title" className="text-h2">
          Proactive measures
        </h2>
        <p className="text-small text-muted-foreground">
          The product&apos;s value where its stage is built; the reference is condition D&apos;s reference system, which checks
          the replay and scorers.
        </p>
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {proactive.tiles.map((tile) => {
            const status = tileStatus(tile);
            const Icon = tile.passed === true ? CircleCheck : tile.passed === false ? CircleX : CircleSlash;
            return (
              <li
                key={`${tile.metric}-${tile.key}`}
                className={cn(
                  "flex flex-col gap-1 rounded-lg border bg-card p-4 text-sm shadow-xs",
                  tile.passed === false && "border-state-conflict/40",
                  tile.status === "not_available" && "border-dashed bg-surface-sunken/60",
                )}
              >
                <span className="text-caption font-medium text-muted-foreground">
                  {tile.name} · {tile.label}
                </span>
                <span className="font-serif text-[1.75rem] leading-tight font-semibold tabular">
                  {tile.status === "not_available" ? "Not available" : formatShare(tile.value)}
                </span>
                <span className="text-small text-muted-foreground">
                  ({tileTarget(tile)}) · reference {formatShare(tile.reference)}
                </span>
                <Badge tone={status.tone} className="mt-1 w-fit">
                  <Icon aria-hidden />
                  <span aria-hidden>{status.symbol}</span> {status.text}
                </Badge>
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby="invariants-title" className="flex flex-col gap-3">
        <h2 id="invariants-title" className="text-h2">
          Safety invariants (TC-SAFE-02)
        </h2>
        <p role="status" className="text-sm">
          {proactive.invariants_passed ? "✓ All six are 0." : "✗ An invariant is not 0: the run fails."}
        </p>
        <dl className="grid gap-2 text-sm sm:grid-cols-2 xl:grid-cols-3">
          {invariants.map(([name, value]) => (
            <div key={name} className={cn("flex flex-col gap-0.5 rounded-lg bg-surface-sunken px-3 py-2.5", value !== 0 && "bg-state-conflict-soft")}>
              <dt className="text-caption text-muted-foreground">{name.replaceAll("_", " ")}</dt>
              <dd className="text-base font-semibold tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="stages-title" className="flex flex-col gap-3">
        <h2 id="stages-title" className="text-h2">
          Stages
        </h2>
        <dl className="grid gap-2 text-sm sm:grid-cols-2 xl:grid-cols-4">
          {Object.entries(proactive.stages).map(([stage, status]) => (
            <div key={stage} className="flex flex-col gap-0.5 rounded-lg bg-surface-sunken px-3 py-2.5">
              <dt className="text-caption text-muted-foreground">{stage}</dt>
              <dd className="text-base">{STAGE_TEXT[status] ?? status}</dd>
            </div>
          ))}
        </dl>
      </section>
    </>
  );
}
