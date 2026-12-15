"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FolderUp, Upload as UploadIcon } from "lucide-react";
import { useId, useRef, useState, type DragEvent } from "react";

import { BatchList, useBatchUpload } from "@/components/documents/batch-upload";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError, describeError, type DocumentSummary, queryKeys, type Upload } from "@/lib/api";
import { documentAnchor } from "@/lib/documents";
import { ACCEPTED, MAX_BATCH_FILES, precheck, uploadDocument } from "@/lib/upload";
import { cn } from "@/lib/utils";

/** Upload a new document, or a new version when ``itemId`` is given (wireframe §2). */
export function useUpload(itemId?: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ file, confirmReupload }: { file: File; confirmReupload?: boolean }) =>
      uploadDocument(file, { itemId, confirmReupload }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.documents }),
  });
}

/** The file was uploaded before (REQ-4.3-05): nothing was added; link to the existing document. */
export function AlreadyUploaded({
  upload,
  documents,
}: {
  upload: Upload;
  documents: DocumentSummary[] | undefined;
}) {
  const id = upload.duplicate_of ?? upload.item_id;
  const existing = documents?.find((d) => d.id === id);
  return (
    <Alert>
      <AlertDescription>
        Already uploaded. Nothing was added.{" "}
        <a className="font-medium underline underline-offset-2" href={`#${documentAnchor(id)}`}>
          {existing ? `Go to “${existing.title}”` : "Go to the document"}
        </a>
      </AlertDescription>
    </Alert>
  );
}

/** Explains a refused upload; for a previously deleted file it offers to upload again. */
export function UploadProblem({ error, onConfirmReupload }: { error: unknown; onConfirmReupload: () => void }) {
  if (error instanceof ApiError && error.code === "previously_deleted") {
    return (
      <Alert variant="warning">
        <AlertTitle>You deleted this file before</AlertTitle>
        <AlertDescription className="flex flex-wrap items-center gap-3">
          <span>Upload it again? It will be read and used like a new document.</span>
          <Button size="sm" variant="outline" onClick={onConfirmReupload}>
            Upload again
          </Button>
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <Alert variant="destructive">
      <AlertDescription>{describeError(error)}</AlertDescription>
    </Alert>
  );
}

export function UploadPanel({ documents }: { documents: DocumentSummary[] | undefined }) {
  const inputId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const upload = useUpload();
  const batch = useBatchUpload();
  const busy = upload.isPending || batch.running;

  /** One file: a single upload. Several: a batch with a status per file (up to 100). */
  function start(chosen: File[]) {
    if (!chosen.length || busy) return;
    upload.reset();
    batch.clear();
    setFile(null);
    if (chosen.length > MAX_BATCH_FILES) {
      setLocalError(`Choose up to ${MAX_BATCH_FILES} files at a time. You chose ${chosen.length}.`);
      return;
    }
    if (chosen.length > 1) {
      setLocalError(null);
      void batch.start(chosen);
      return;
    }
    const only = chosen[0]!;
    const problem = precheck(only);
    setLocalError(problem);
    setFile(only);
    if (!problem) upload.mutate({ file: only });
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    start(Array.from(event.dataTransfer.files));
  }

  return (
    <div className="flex flex-col gap-3">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          "flex flex-col items-center gap-3 rounded-xl border-2 border-dashed bg-card px-6 py-10 text-center text-sm transition-colors",
          dragging ? "border-primary bg-primary-soft" : "border-border hover:border-primary/40",
        )}
      >
        <span className={cn("flex size-12 items-center justify-center rounded-full transition-transform", dragging ? "scale-110 bg-primary text-primary-foreground" : "bg-primary-soft text-primary")}>
          <FolderUp aria-hidden className="size-6" />
        </span>
        <p className="text-h3 font-semibold text-foreground">{dragging ? "Drop to upload" : "Drop files here"}</p>
        <p className="max-w-md text-muted-foreground">Drop PDF, DOCX or TXT files, or emails saved as EML, here (up to 50 MB each, 100 at a time), or</p>
        <input
          ref={input}
          id={inputId}
          type="file"
          accept={ACCEPTED}
          multiple
          className="sr-only"
          // The visible "Choose files" button opens it; a hidden second Tab stop would be
          // invisible to keyboard users (WCAG 2.4.7).
          tabIndex={-1}
          onChange={(e) => {
            start(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
        />
        <Button type="button" variant="primary" onClick={() => input.current?.click()} disabled={busy}>
          <UploadIcon aria-hidden />
          {upload.isPending ? `Uploading ${file?.name ?? ""}…` : batch.running ? "Uploading…" : "Choose files"}
        </Button>
        <label htmlFor={inputId} className="sr-only">
          Upload documents
        </label>
        <p aria-hidden className="flex flex-wrap justify-center gap-1.5 text-caption text-muted-foreground">
          {["PDF", "DOCX", "TXT", "EML"].map((type) => (
            <span key={type} className="rounded-sm border bg-surface-sunken px-1.5 py-0.5 font-mono">
              {type}
            </span>
          ))}
        </p>
      </div>
      <div role="status" aria-live="polite" className="text-sm">
        {upload.isSuccess && !upload.data.duplicate_of ? `Uploaded “${file?.name}”. Reading it now.` : null}
      </div>
      {upload.isSuccess && upload.data.duplicate_of ? <AlreadyUploaded upload={upload.data} documents={documents} /> : null}
      <BatchList entries={batch.entries} running={batch.running} documents={documents} onUploadAgain={(i) => void batch.uploadAgain(i)} />
      {localError ? (
        <Alert variant="destructive">
          <AlertDescription>{localError}</AlertDescription>
        </Alert>
      ) : null}
      {upload.isError ? (
        <UploadProblem
          error={upload.error}
          onConfirmReupload={() => file && upload.mutate({ file, confirmReupload: true })}
        />
      ) : null}
    </div>
  );
}
