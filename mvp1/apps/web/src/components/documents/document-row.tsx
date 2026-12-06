"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { useDocumentProgress } from "@/components/documents/use-progress";
import { AlreadyUploaded, UploadProblem, useUpload } from "@/components/documents/upload-panel";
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
import { documentAnchor, formatBytes, statusView } from "@/lib/documents";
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
    <ol className="flex flex-col gap-1 text-sm" aria-label="Version history">
      {(doc.data.versions ?? []).map((v, index) => {
        const status = statusView(v);
        return (
          <li key={v.id} className="flex flex-wrap items-center gap-2">
            <span className="font-medium">v{v.version_no}</span>
            <span className="text-muted-foreground">
              {v.original_filename ?? "file"} · {formatBytes(v.size_bytes)} · {day(v.created_at)}
            </span>
            <Badge tone={status.tone}>{status.text}</Badge>
            {index === 0 ? <Badge>Current</Badge> : <span className="text-xs text-muted-foreground">kept for history questions</span>}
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

  return (
    <li
      id={documentAnchor(document.id)}
      tabIndex={-1}
      className="flex scroll-mt-4 flex-col gap-2 px-4 py-3 target:bg-accent focus-visible:outline-2 focus-visible:outline-ring"
      aria-labelledby={titleId}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <p id={titleId} className="font-medium">
          {document.title}
        </p>
        <span className="text-sm text-muted-foreground">
          v{current.version_no}
          {current.page_count ? ` · ${current.page_count} page${current.page_count === 1 ? "" : "s"}` : ""}
          {current.size_bytes ? ` · ${formatBytes(current.size_bytes)}` : ""}
        </span>
        <Badge tone={status.tone}>{status.text}</Badge>
        <div className="ml-auto flex flex-wrap gap-2">
          <Button
            variant="ghost"
            size="sm"
            aria-expanded={showHistory}
            aria-label={`${showHistory ? "Hide versions" : "Versions"} of ${document.title}`}
            onClick={() => setShowHistory((v) => !v)}
          >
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
            {replace.isPending ? "Uploading…" : "Replace"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            aria-label={`Delete ${document.title}`}
            onClick={() => setConfirming(true)}
            disabled={remove.isPending}
          >
            Delete
          </Button>
        </div>
      </div>
      {status.busy ? (
        <div className="flex items-center gap-2" role="status" aria-live="polite">
          <progress className="h-2 w-48 accent-primary" max={100} value={pct} aria-label={`Processing ${document.title}`} />
          <span className="text-xs text-muted-foreground">{status.text}… {pct}%</span>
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
            Every version is deleted and this can&apos;t be undone. It stops being used at once and is removed
            from every store within a minute; you&apos;ll see when that is verified. Uploading the same file
            later asks you first.
          </AlertDialogDescription>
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
