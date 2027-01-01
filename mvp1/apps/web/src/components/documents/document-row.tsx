"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { History as HistoryIcon, RefreshCw, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useDocumentProgress } from "@/components/documents/use-progress";
import { AlreadyUploaded, UploadProblem, useUpload } from "@/components/documents/upload-panel";
import { GoalsAtRisk } from "@/components/goals/goals-at-risk";
import { PipelineSteps } from "@/components/memory-ui/pipeline-steps";
import { SourceTile } from "@/components/memory-ui/source";
import { PanelError, Pending } from "@/components/panel-state";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, describeError, type DocumentSummary, queryKeys, unwrap } from "@/lib/api";
import { documentAnchor, extractionView, formatBytes, statusView } from "@/lib/documents";
import { ACCEPTED, precheck } from "@/lib/upload";

function day(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

function History({ itemId }: { itemId: string }) {
  const doc = useQuery({
    queryKey: queryKeys.document(itemId),
    queryFn: () => unwrap(api().GET("/api/v1/documents/{item_id}", { params: { path: { item_id: itemId } } })),
  });
  if (doc.isPending) return <Pending label="Loading versions" />;
  if (doc.isError) return <PanelError error={doc.error} onRetry={() => void doc.refetch()} />;
  return (
    <ol className="flex flex-col gap-1.5 rounded-lg bg-surface-sunken p-3 text-sm" aria-label="Version history">
      {(doc.data.versions ?? []).map((v, index) => {
        const status = statusView(v);
        const extraction = extractionView(v);
        return (
          <li key={v.id} className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-small font-medium">v{v.version_no}</span>
            <span className="text-muted-foreground">
              {v.original_filename ?? "file"} · {formatBytes(v.size_bytes)} · {day(v.created_at)}
            </span>
            <Badge tone={status.tone}>{status.text}</Badge>
            {extraction ? <Badge tone={extraction.tone}>{extraction.text}</Badge> : null}
            {index === 0 ? <Badge tone="good">Current</Badge> : <span className="text-caption text-muted-foreground">kept for history questions</span>}
          </li>
        );
      })}
    </ol>
  );
}

export function DocumentRow({
  document,
  onDeleted,
}: {
  document: DocumentSummary;
  onDeleted: (requestId: string, title: string) => void;
}) {
  const queryClient = useQueryClient();
  const current = document.current_version;
  const status = statusView(current);
  const extraction = status.busy ? null : extractionView(current);
  const progress = useDocumentProgress(document.id, status.busy);
  const [showHistory, setShowHistory] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [replacement, setReplacement] = useState<File | null>(null);
  const [replaceError, setReplaceError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const replace = useUpload(document.id);
  const remove = useMutation({
    mutationFn: () =>
      unwrap(api().DELETE("/api/v1/documents/{item_id}", { params: { path: { item_id: document.id } } })),
    onSuccess: (accepted) => {
      onDeleted(accepted.deletion_request_id, document.title);
      void queryClient.invalidateQueries({ queryKey: queryKeys.documents });
      void queryClient.invalidateQueries({ queryKey: queryKeys.deletions });
    },
  });
  const pct = progress?.pct ?? (current.parse_status === "parsing" ? 50 : 0);
  const titleId = `doc-${document.id}`;
  // No spinner runs longer than 10 s without saying why (wireframes rule 2).
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!status.busy) return;
    const timer = window.setTimeout(() => setSlow(true), 10_000);
    return () => window.clearTimeout(timer);
  }, [status.busy]);
  // The steps follow the reported progress: Uploaded is done once the file is in.
  const step = current.parse_status === "queued" ? 1 : pct < 40 ? 1 : pct < 80 ? 2 : 3;

  return (
    <li
      id={documentAnchor(document.id)}
      tabIndex={-1}
      className="flex scroll-mt-20 flex-col gap-3 px-4 py-3.5 transition-colors target:bg-primary-soft hover:bg-muted/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
      aria-labelledby={titleId}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <SourceTile type={document.title.toLowerCase().endsWith(".eml") ? "email" : "document"} />
        <div className="flex min-w-0 flex-1 flex-col">
          <p id={titleId} className="truncate font-medium text-foreground">
            {document.title}
          </p>
          <span className="text-small text-muted-foreground tabular">
            v{current.version_no}
            {current.page_count ? ` · ${current.page_count} page${current.page_count === 1 ? "" : "s"}` : ""}
            {current.size_bytes ? ` · ${formatBytes(current.size_bytes)}` : ""}
          </span>
        </div>
        <Badge tone={status.tone} className="max-w-full whitespace-normal">{status.text}</Badge>
        {extraction && extraction.tone !== "neutral" ? (
          <Badge tone={extraction.tone} className="max-w-full whitespace-normal">{extraction.text}</Badge>
        ) : null}
        <div className="flex flex-wrap gap-1 sm:ml-2">
          <Button
            variant="ghost"
            size="sm"
            aria-expanded={showHistory}
            aria-label={`${showHistory ? "Hide versions" : "Versions"} of ${document.title}`}
            onClick={() => setShowHistory((v) => !v)}
          >
            <HistoryIcon aria-hidden />
            {showHistory ? "Hide versions" : "Versions"}
          </Button>
          <input
            ref={input}
            type="file"
            accept={ACCEPTED}
            className="sr-only"
            tabIndex={-1}
            aria-hidden
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (!file) return;
              replace.reset();
              const problem = precheck(file);
              setReplaceError(problem);
              setReplacement(file);
              if (!problem) replace.mutate({ file });
            }}
          />
          <Button
            variant="outline"
            size="sm"
            aria-label={`Replace ${document.title} with a new version`}
            onClick={() => input.current?.click()}
            disabled={replace.isPending || status.busy}
          >
            <RefreshCw aria-hidden />
            {replace.isPending ? "Uploading…" : "Replace"}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            aria-label={`Delete ${document.title}`}
            onClick={() => setConfirming(true)}
            disabled={remove.isPending}
            className="text-destructive hover:bg-state-conflict-soft hover:text-destructive"
          >
            <Trash2 aria-hidden />
            Delete
          </Button>
        </div>
      </div>
      {status.busy ? (
        <div className="flex flex-col gap-2 rounded-lg bg-surface-sunken px-3 py-2.5 sm:ml-12">
          <PipelineSteps current={step} label={`Processing steps of ${document.title}`} />
          <div className="flex flex-wrap items-center gap-2" role="status" aria-live="polite">
            <progress className="h-1.5 w-48 overflow-hidden rounded-full accent-primary [&::-moz-progress-bar]:bg-primary [&::-webkit-progress-bar]:bg-border [&::-webkit-progress-value]:rounded-full [&::-webkit-progress-value]:bg-primary" max={100} value={pct} aria-label={`Processing ${document.title}`} />
            <span className="text-caption text-muted-foreground tabular">{status.text}… {pct}%</span>
            {slow ? <span className="text-caption text-muted-foreground">Still reading: large PDFs can take a minute.</span> : null}
          </div>
        </div>
      ) : null}
      {replaceError ? <p role="alert" className="text-sm text-destructive">{replaceError}</p> : null}
      {replace.isSuccess && replace.data.duplicate_of ? <AlreadyUploaded upload={replace.data} documents={undefined} /> : null}
      {replace.isError ? (
        <UploadProblem
          error={replace.error}
          onConfirmReupload={() => replacement && replace.mutate({ file: replacement, confirmReupload: true })}
        />
      ) : null}
      {remove.isError ? <p role="alert" className="text-sm text-destructive">{describeError(remove.error)}</p> : null}
      {showHistory ? <History itemId={document.id} /> : null}
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogTitle>Delete “{document.title}”?</AlertDialogTitle>
          <AlertDialogDescription>
            Autonoetic deletes every version, and you can&apos;t undo this. It stops using the file at once, then
            removes it and shows you when that is verified. Its audit log keeps only IDs and hashes, no content, so
            uploading the same file later asks you first.
          </AlertDialogDescription>
          {/* Mounted only while the dialog is open: it reads goals only when asked to delete. */}
          <GoalsAtRisk documentId={document.id} />
          <AlertDialogFooter>
            <AlertDialogCancel>Keep</AlertDialogCancel>
            <AlertDialogAction destructive onClick={() => remove.mutate()}>
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </li>
  );
}
