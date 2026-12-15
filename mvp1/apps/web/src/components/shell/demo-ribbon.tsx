"use client";

import { FlaskConical, X } from "lucide-react";
import { useState } from "react";

const KEY = "autonoetic-demo-ribbon-hidden";

/** The demo-data note as a slim ribbon (plan §6), hideable for this browser session only. */
export function DemoRibbon({ world }: { world: string }) {
  const [hidden, setHidden] = useState(() => {
    try {
      return window.sessionStorage.getItem(KEY) === "1";
    } catch {
      return false; // storage blocked: the note stays
    }
  });
  if (hidden) return null;
  return (
    <div role="note" aria-label="Demo data" className="border-b border-primary/15 bg-primary-soft">
      <div className="mx-auto flex w-full max-w-[1200px] items-center gap-2 px-4 py-1.5 text-small text-primary-soft-foreground md:px-6">
        <FlaskConical aria-hidden className="size-3.5 shrink-0" />
        <p className="min-w-0 flex-1">
          <span className="font-semibold">Demo data</span> · loaded from the synthetic world {world.toUpperCase()}. Nothing
          here is real, and an operator can reset it.
        </p>
        <button
          type="button"
          aria-label="Hide the demo data note for this session"
          onClick={() => {
            setHidden(true);
            try {
              window.sessionStorage.setItem(KEY, "1");
            } catch {
              // storage blocked: hidden until the next page load
            }
          }}
          className="inline-flex size-6 shrink-0 items-center justify-center rounded-md hover:bg-card/60"
        >
          <X aria-hidden className="size-3.5" />
        </button>
      </div>
    </div>
  );
}
