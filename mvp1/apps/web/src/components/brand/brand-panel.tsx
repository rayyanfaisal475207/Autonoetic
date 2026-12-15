import { FileCheck2, SlidersHorizontal, Trash2 } from "lucide-react";

import { LogoMark } from "@/components/brand/logo";

const TRUST = [
  { icon: FileCheck2, text: "Every answer cites its source" },
  { icon: SlidersHorizontal, text: "You choose what is used" },
  { icon: Trash2, text: "Delete means deleted" },
] as const;

/** Faint orbit lines behind the brand panel: the logo's motif, large. */
function Orbits() {
  return (
    <svg aria-hidden viewBox="0 0 600 600" fill="none" className="pointer-events-none absolute -right-40 -top-24 h-[44rem] w-[44rem] opacity-[0.16]">
      <circle cx="300" cy="300" r="120" stroke="white" strokeWidth="1.5" />
      <circle cx="300" cy="300" r="190" stroke="white" strokeWidth="1.2" strokeDasharray="4 8" />
      <path d="M440 90 A270 270 0 1 0 568 260" stroke="white" strokeWidth="1.5" strokeLinecap="round" />
      <circle cx="300" cy="300" r="34" fill="white" />
      <circle cx="66" cy="435" r="9" fill="white" />
      <circle cx="489" cy="300" r="5" fill="white" />
    </svg>
  );
}

/**
 * The sign-in side of the split layout (plan §7.1): the brand gradient, the mark, the serif
 * headline and three trust points. On a phone it shrinks to a header band.
 */
export function BrandPanel() {
  return (
    <aside
      aria-label="About Autonoetic"
      className="relative isolate overflow-hidden bg-[image:var(--brand-gradient)] text-white lg:flex lg:min-h-dvh lg:flex-col lg:justify-between"
    >
      <Orbits />
      <div className="relative flex items-center gap-2.5 px-6 pt-6 sm:px-10 lg:pt-10">
        <LogoMark className="size-7 text-white" />
        <span className="font-serif text-[1.375rem] font-semibold leading-none tracking-[-0.02em]">Autonoetic</span>
      </div>
      <div className="relative px-6 pb-7 pt-5 sm:px-10 lg:pb-16">
        <p className="max-w-md font-serif text-[1.625rem] font-semibold leading-tight tracking-[-0.02em] text-balance lg:text-[2.75rem] lg:leading-[1.1]">
          Your memory, with its evidence.
        </p>
        <p className="mt-3 hidden max-w-md text-[0.9375rem] leading-relaxed text-white/80 lg:block">
          A personal world model that remembers what is true, when it was true, and how you know it.
        </p>
        <ul className="mt-10 hidden flex-col gap-4 lg:flex">
          {TRUST.map(({ icon: Icon, text }) => (
            <li key={text} className="flex items-center gap-3 text-[0.9375rem] text-white/90">
              <span className="inline-flex size-8 items-center justify-center rounded-full bg-white/12 ring-1 ring-white/20">
                <Icon aria-hidden className="size-4" />
              </span>
              {text}
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}
