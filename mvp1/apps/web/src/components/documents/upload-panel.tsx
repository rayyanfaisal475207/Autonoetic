"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Upload as UploadIcon } from "lucide-react";
import { useId, useRef, useState, type DragEvent } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError, describeError, type DocumentSummary, queryKeys } from "@/lib/api";
import { duplicateOf } from "@/lib/documents";
import { ACCEPTED, precheck, uploadDocument } from "@/lib/upload";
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

/** Explains a refused upload; for a previously deleted file it offers to upload again. */
export function UploadProblem({
  error,
  documents,
  onConfirmReupload,
}: {
  error: unknown;
  documents: DocumentSummary[] | undefined;
  onConfirmReupload: () => void;
}) {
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
  if (error instanceof ApiError && error.code === "duplicate_upload") {
    const existing = documents?.find((d) => d.id === duplicateOf(error.problem.detail));
    return (
      <Alert>
        <AlertDescription>
          Already uploaded{existing ? ` as “${existing.title}”` : ""}. Nothing was added.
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

  function start(chosen: File | undefined) {
    if (!chosen) return;
    upload.reset();
    const problem = precheck(chosen);
    setLocalError(problem);
    setFile(chosen);
    if (!problem) upload.mutate({ file: chosen });
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    start(event.dataTransfer.files[0]);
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
          "flex flex-col items-center gap-2 rounded-lg border border-dashed p-6 text-center text-sm",
          dragging ? "border-ring bg-accent" : "",
        )}
      >
        <UploadIcon aria-hidden className="size-5 text-muted-foreground" />
        <p>Drop a PDF, DOCX or TXT file here (up to 50 MB), or</p>
        <input
          ref={input}
          id={inputId}
          type="file"
          accept={ACCEPTED}
          className="sr-only"
          // The visible "Choose a file" button opens it; a hidden second Tab stop would be
          // invisible to keyboard users (WCAG 2.4.7).
          tabIndex={-1}
          onChange={(e) => {
            start(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <Button type="button" variant="outline" size="sm" onClick={() => input.current?.click()} disabled={upload.isPending}>
          {upload.isPending ? `Uploading ${file?.name ?? ""}…` : "Choose a file"}
        </Button>
        <label htmlFor={inputId} className="sr-only">
          Upload a document
        </label>
      </div>
      <div role="status" aria-live="polite" className="text-sm">
        {upload.isSuccess ? `Uploaded “${file?.name}”. Reading it now.` : null}
      </div>
      {localError ? (
        <Alert variant="destructive">
          <AlertDescription>{localError}</AlertDescription>
        </Alert>
      ) : null}
      {upload.isError ? (
        <UploadProblem
          error={upload.error}
          documents={documents}
          onConfirmReupload={() => file && upload.mutate({ file, confirmReupload: true })}
        />
      ) : null}
    </div>
  );
}
