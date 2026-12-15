import { cn } from "@/lib/utils";

export type IllustrationKind = "documents" | "memory" | "review" | "briefs" | "connections" | "people" | "generic";

/**
 * Small inline SVGs built from the logo's orbit motif (plan §4.5): a dot, arcs and dashed paths
 * in the soft brand and evidence tints. Decorative; the empty state's text says everything.
 */
export function Illustration({ kind = "generic", className }: { kind?: IllustrationKind; className?: string }) {
  return (
    <svg viewBox="0 0 120 96" fill="none" aria-hidden className={cn("h-20 w-auto", className)}>
      <circle cx="60" cy="48" r="38" fill="var(--primary-soft)" />
      <path d="M86.9 21.1 A38 38 0 1 0 97.3 41.5" stroke="var(--primary)" strokeOpacity="0.35" strokeWidth="1.5" strokeDasharray="3 4" strokeLinecap="round" />
      {kind === "documents" ? (
        <>
          <rect x="42" y="26" width="30" height="40" rx="4" fill="var(--card)" stroke="var(--primary)" strokeWidth="1.5" />
          <rect x="50" y="32" width="30" height="40" rx="4" fill="var(--card)" stroke="var(--primary)" strokeWidth="1.5" />
          <path d="M56 42h18M56 48h18M56 54h11" stroke="var(--evidence)" strokeWidth="1.5" strokeLinecap="round" />
        </>
      ) : null}
      {kind === "memory" ? (
        <>
          <path d="M40 30v36" stroke="var(--primary)" strokeOpacity="0.5" strokeWidth="1.5" strokeDasharray="2 3" />
          <circle cx="40" cy="34" r="4" fill="var(--card)" stroke="var(--primary)" strokeWidth="1.5" />
          <circle cx="40" cy="62" r="5" fill="var(--primary)" />
          <rect x="52" y="28" width="32" height="12" rx="6" fill="var(--card)" stroke="var(--border)" />
          <rect x="52" y="55" width="36" height="14" rx="7" fill="var(--evidence-soft)" stroke="var(--evidence)" strokeWidth="1.2" />
        </>
      ) : null}
      {kind === "review" ? (
        <>
          <rect x="34" y="32" width="24" height="32" rx="5" fill="var(--card)" stroke="var(--primary)" strokeWidth="1.5" />
          <rect x="62" y="32" width="24" height="32" rx="5" fill="var(--card)" stroke="var(--evidence)" strokeWidth="1.5" />
          <path d="M53 74l7-6 7 6" stroke="var(--primary)" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
          <circle cx="46" cy="44" r="4" fill="var(--primary-soft)" stroke="var(--primary)" />
          <circle cx="74" cy="44" r="4" fill="var(--evidence-soft)" stroke="var(--evidence)" />
        </>
      ) : null}
      {kind === "briefs" ? (
        <>
          <rect x="40" y="24" width="40" height="48" rx="5" fill="var(--card)" stroke="var(--primary)" strokeWidth="1.5" />
          <path d="M48 36h24M48 44h18" stroke="var(--primary)" strokeOpacity="0.6" strokeWidth="1.5" strokeLinecap="round" />
          <rect x="47" y="52" width="10" height="6" rx="3" fill="var(--evidence-soft)" stroke="var(--evidence)" />
          <rect x="60" y="52" width="10" height="6" rx="3" fill="var(--evidence-soft)" stroke="var(--evidence)" />
        </>
      ) : null}
      {kind === "connections" ? (
        <>
          <circle cx="36" cy="48" r="9" fill="var(--card)" stroke="var(--primary)" strokeWidth="1.5" />
          <circle cx="84" cy="34" r="8" fill="var(--card)" stroke="var(--evidence)" strokeWidth="1.5" />
          <circle cx="84" cy="64" r="8" fill="var(--card)" stroke="var(--evidence)" strokeWidth="1.5" />
          <path d="M45 46l30-10M45 50l30 12" stroke="var(--primary)" strokeOpacity="0.5" strokeWidth="1.5" strokeDasharray="3 3" />
        </>
      ) : null}
      {kind === "people" ? (
        <>
          <circle cx="50" cy="42" r="9" fill="var(--card)" stroke="var(--primary)" strokeWidth="1.5" />
          <path d="M34 68c2-9 9-13 16-13s14 4 16 13" stroke="var(--primary)" strokeWidth="1.5" strokeLinecap="round" />
          <circle cx="76" cy="46" r="7" fill="var(--evidence-soft)" stroke="var(--evidence)" strokeWidth="1.5" />
          <path d="M66 68c1-7 5-10 10-10s9 3 10 10" stroke="var(--evidence)" strokeWidth="1.5" strokeLinecap="round" />
        </>
      ) : null}
      {kind === "generic" ? (
        <>
          <circle cx="60" cy="48" r="9" fill="var(--primary)" />
          <circle cx="31" cy="66" r="4" fill="var(--evidence)" />
        </>
      ) : null}
    </svg>
  );
}
