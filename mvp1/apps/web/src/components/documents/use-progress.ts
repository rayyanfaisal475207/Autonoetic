"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { queryKeys } from "@/lib/api";
import { TERMINAL } from "@/lib/documents";

interface JobProgress {
  event: "job.progress";
  document_id: string;
  stage: string;
  pct: number;
}

/**
 * Follow one document's processing over SSE (`GET /documents/{id}/events`). When it finishes,
 * the document list is reloaded from the API. Without EventSource (or if the stream drops) the
 * list's own polling still catches up, so this only makes progress appear sooner.
 */
export function useDocumentProgress(itemId: string, active: boolean): JobProgress | null {
  const queryClient = useQueryClient();
  const [progress, setProgress] = useState<JobProgress | null>(null);

  useEffect(() => {
    if (!active || typeof EventSource === "undefined") return;
    const source = new EventSource(`/api/v1/documents/${encodeURIComponent(itemId)}/events`);
    source.addEventListener("job.progress", (message) => {
      try {
        const data = JSON.parse((message as MessageEvent<string>).data) as JobProgress;
        setProgress(data);
        if (TERMINAL.has(data.stage)) {
          source.close();
          void queryClient.invalidateQueries({ queryKey: queryKeys.documents });
        }
      } catch {
        // Ignore a malformed frame; polling keeps the list correct.
      }
    });
    source.onerror = () => source.close();
    return () => source.close();
  }, [active, itemId, queryClient]);

  return active ? progress : null;
}
