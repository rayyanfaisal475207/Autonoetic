"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { SourceIcon } from "@/components/memory-ui/source";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { describeError, type DocumentSummary, queryKeys, type Upload } from "@/lib/api";
import { documentAnchor } from "@/lib/documents";
import { BATCH_CHUNK, precheck, uploadBatch, uploadDocument } from "@/lib/upload";

type Status = "waiting" | "uploading" | "created" | "duplicate" | "rejected" | "not_sent";

export interface BatchEntry {
  file: File;
  status: Status;
  upload?: Upload;
  code?: string;
  reason?: string;
}

const STATUS: Record<Status, { text: string; tone: "good" | "warning" | "bad" | "neutral" }> = {
  waiting: { text: "Waiting", tone: "neutral" },
  uploading: { text: "Uploading…", tone: "neutral" },
  created: { text: "Uploaded", tone: "good" },
  duplicate: { text: "Already uploaded", tone: "neutral" },
  rejected: { text: "Refused", tone: "bad" },
  not_sent: { text: "Not uploaded", tone: "warning" },
};

/**
 * Upload several files (REQ-4.3-01): checked locally, then sent in requests of ``BATCH_CHUNK``
 * so each file's status shows as soon as its part of the batch is answered. The API counts
 * every file against the upload window; a refused request marks the files it held, and the
 * rest of the batch, as not uploaded with the reason.
 */
export function useBatchUpload() {
  const queryClient = useQueryClient();
  const [entries, setEntries] = useState<BatchEntry[]>([]);
  const [running, setRunning] = useState(false);

  const update = (index: number, change: Partial<BatchEntry>) =>
    setEntries((current) => current.map((e, i) => (i === index ? { ...e, ...change } : e)));

  async function start(files: File[]) {
    const initial: BatchEntry[] = files.map((file) => {
      const problem = precheck(file);
      return problem ? { file, status: "rejected", reason: problem } : { file, status: "waiting" };
    });
    setEntries(initial);
    setRunning(true);
    const queue = initial.map((e, index) => ({ e, index })).filter(({ e }) => e.status === "waiting");
    try {
      for (let at = 0; at < queue.length; at += BATCH_CHUNK) {
        const chunk = queue.slice(at, at + BATCH_CHUNK);
        for (const { index } of chunk) update(index, { status: "uploading" });
        try {
          const result = await uploadBatch(chunk.map(({ e }) => e.file));
          result.items.forEach((item, i) => {
            const index = chunk[i]!.index;
            update(index, {
              status: item.status,
              upload: item.document ?? undefined,
              code: item.error?.code,
              reason: item.error ? (item.error.detail ?? item.error.code) : undefined,
            });
          });
        } catch (error) {
          const reason = describeError(error);
          for (const { index } of queue.slice(at)) update(index, { status: "not_sent", reason });
          break;
        }
      }
    } finally {
      setRunning(false);
      void queryClient.invalidateQueries({ queryKey: queryKeys.documents });
    }
  }

  async function uploadAgain(index: number) {
    const entry = entries[index];
    if (!entry) return;
    update(index, { status: "uploading", reason: undefined, code: undefined });
    try {
      const upload = await uploadDocument(entry.file, { confirmReupload: true });
      update(index, { status: upload.duplicate_of ? "duplicate" : "created", upload });
      void queryClient.invalidateQueries({ queryKey: queryKeys.documents });
    } catch (error) {
      update(index, { status: "rejected", reason: describeError(error) });
    }
  }

  return { entries, running, start, uploadAgain, clear: () => setEntries([]) };
}

function summary(entries: BatchEntry[], running: boolean): string {
  const count = (status: Status) => entries.filter((e) => e.status === status).length;
  const done = entries.length - count("waiting") - count("uploading");
  if (running) return `Uploading ${entries.length} files: ${done} of ${entries.length} done.`;
  const parts = [`Uploaded ${count("created")} of ${entries.length} files.`];
  if (count("duplicate")) parts.push(`${count("duplicate")} already uploaded.`);
  if (count("rejected")) parts.push(`${count("rejected")} refused.`);
  if (count("not_sent")) parts.push(`${count("not_sent")} not uploaded.`);
  return parts.join(" ");
}

export function BatchList({
  entries,
  running,
  documents,
  onUploadAgain,
}: {
  entries: BatchEntry[];
  running: boolean;
  documents: DocumentSummary[] | undefined;
  onUploadAgain: (index: number) => void;
}) {
  if (!entries.length) return null;
  return (
    <div className="flex flex-col gap-2">
      <p role="status" aria-live="polite" className="text-sm font-medium">
        {summary(entries, running)}
      </p>
      {/* A long batch scrolls; focusable so keyboard users can scroll it too (WCAG 2.1.1). */}
      <ol
        aria-label="Files in this upload"
        tabIndex={0}
        className="flex max-h-80 flex-col divide-y overflow-auto rounded-lg border bg-card text-sm shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {entries.map((entry, index) => {
          const view = STATUS[entry.status];
          const existingId = entry.status === "duplicate" ? (entry.upload?.duplicate_of ?? entry.upload?.item_id) : undefined;
          const existing = documents?.find((d) => d.id === existingId);
          return (
            <li key={`${entry.file.name}-${index}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
              <SourceIcon type={entry.file.name.toLowerCase().endsWith(".eml") ? "email" : "document"} className="size-4" />
              <span className="min-w-0 break-all">{entry.file.name}</span>
              <Badge tone={view.tone}>{view.text}</Badge>
              {existingId ? (
                <a className="underline underline-offset-2" href={`#${documentAnchor(existingId)}`}>
                  {existing ? `Go to “${existing.title}”` : "Go to the document"}
                </a>
              ) : null}
              {entry.reason ? <span className="text-muted-foreground">{entry.reason}</span> : null}
              {entry.code === "previously_deleted" ? (
                <Button size="sm" variant="outline" onClick={() => onUploadAgain(index)} aria-label={`Upload ${entry.file.name} again`}>
                  Upload again
                </Button>
              ) : null}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
