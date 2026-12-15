"use client";

import type { PersonDetail } from "@/lib/api";
import { initials } from "@/components/ui/avatar";
import { cn } from "@/lib/utils";

type Relation = PersonDetail["relationships"][number];

const W = 420;
const H = 260;
const CX = W / 2;
const CY = H / 2;

/** Shorten a name so it fits under its node. */
function short(name: string, max = 16): string {
  return name.length <= max ? name : `${name.slice(0, max - 1)}…`;
}

/**
 * A small radial picture of a person's relationships (plan §7.5): the person in the middle,
 * each related person or project around them. A disputed link is dashed. It repeats the list
 * beside it (only short names), so it is hidden from assistive tech.
 */
export function RelationshipGraph({ name, relations }: { name: string; relations: Relation[] }) {
  const shown = relations.slice(0, 8);
  const r = shown.length <= 3 ? 88 : 100;
  const nodes = shown.map((rel, i) => {
    const angle = -Math.PI / 2 + (i * 2 * Math.PI) / shown.length;
    return { rel, x: CX + Math.cos(angle) * r * 1.55, y: CY + Math.sin(angle) * r * 0.95 };
  });
  return (
    <svg
      aria-hidden
      viewBox={`0 0 ${W} ${H}`}
      className="h-auto w-full max-w-[420px] self-center text-muted-foreground"
    >
      {nodes.map(({ rel, x, y }) => (
        <line
          key={`edge-${rel.fact_id}-${rel.direction}`}
          x1={CX}
          y1={CY}
          x2={x}
          y2={y}
          strokeWidth={2}
          strokeLinecap="round"
          strokeDasharray={rel.claim_status === "disputed" ? "5 5" : undefined}
          className={rel.claim_status === "disputed" ? "stroke-state-conflict" : "stroke-border"}
        />
      ))}
      <circle cx={CX} cy={CY} r={26} className="fill-primary" />
      <text x={CX} y={CY + 5} textAnchor="middle" className="fill-primary-foreground text-[14px] font-semibold">
        {initials(name)}
      </text>
      {nodes.map(({ rel, x, y }) => (
        <g key={`node-${rel.fact_id}-${rel.direction}`}>
          <circle
            cx={x}
            cy={y}
            r={16}
            strokeWidth={2}
            className={cn("fill-card", rel.claim_status === "disputed" ? "stroke-state-conflict" : "stroke-primary/60")}
          />
          <text x={x} y={y + 4} textAnchor="middle" className="fill-foreground text-[10px] font-semibold">
            {initials(rel.other_name)}
          </text>
          {/* Names sit on the side away from the centre, so no line runs through them. */}
          <text x={x} y={y < CY - 1 ? y - 24 : y + 31} textAnchor="middle" className="fill-muted-foreground text-[11px]">
            {short(rel.other_name)}
          </text>
        </g>
      ))}
    </svg>
  );
}
