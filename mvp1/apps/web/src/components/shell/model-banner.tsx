"use client";

import { useQuery } from "@tanstack/react-query";
import { CloudOff } from "lucide-react";

import { api, queryKeys, unwrap } from "@/lib/api";

/** How often the shell asks /health whether the model gateway is degraded (REQ-4.22-05). */
export const MODEL_HEALTH_POLL_MS = 60_000;

/**
 * The degraded-model banner (MVP3 R1, REQ-4.22-05): shown while a model route's circuit is open
 * or half-open, so answers that come from a fallback model, a template or an abstention are
 * never a silent change. Nothing shows while the check itself fails: the pages say that.
 */
export function ModelBanner() {
  const health = useQuery({
    queryKey: queryKeys.health,
    queryFn: () => unwrap(api().GET("/api/v1/health")),
    refetchInterval: MODEL_HEALTH_POLL_MS,
  });
  if (health.data?.components?.model?.status !== "degraded") return null;
  return (
    <div role="status" className="border-b border-state-possible/25 bg-state-possible-soft">
      <p className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center gap-x-1.5 gap-y-1 px-4 py-2 text-sm md:px-6">
        <CloudOff aria-hidden className="size-4 shrink-0 text-state-possible" />
        <strong className="text-state-possible">Autonoetic&apos;s AI is having trouble.</strong> Answers and briefs may
        come from a backup AI or a fixed template, or may be unavailable for now. Your data is unaffected.
      </p>
    </div>
  );
}
