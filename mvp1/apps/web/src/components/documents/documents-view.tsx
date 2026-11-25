"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { DeletionsPanel } from "@/components/documents/deletions-panel";
import { DocumentRow } from "@/components/documents/document-row";
import { UploadPanel } from "@/components/documents/upload-panel";
import { PanelError, Pending } from "@/components/panel-state";
import { api, queryKeys, unwrap } from "@/lib/api";
import { statusView } from "@/lib/documents";

export function DocumentsView() {
  const documents = useQuery({
    queryKey: queryKeys.documents,
    queryFn: () => unwrap(api().GET("/api/v1/documents")),
    // Safety net next to the SSE stream: keep polling while anything is still being read.
    refetchInterval: (query) =>
      query.state.data?.some((d) => statusView(d.current_version).busy) ? 3000 : false,
  });
  // Titles of documents deleted in this tab, for the deletion list (the API keeps only IDs).
  const [deletedTitles, setDeletedTitles] = useState<Record<string, string>>({});
  const titles: Record<string, string> = { ...deletedTitles };
  for (const doc of documents.data ?? []) titles[doc.id] = doc.title;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Documents</h1>
        <p className="text-sm text-muted-foreground">
          Files Autonoetic reads and cites. Replacing a file keeps older versions for history questions;
          deleting removes every version from every store.
        </p>
      </div>
      <UploadPanel documents={documents.data} />
      <section aria-labelledby="documents-title" className="flex flex-col gap-2">
        <h2 id="documents-title" className="text-base font-semibold">
          Your documents
        </h2>
        {documents.isPending ? <Pending label="Loading documents" /> : null}
        {documents.isError ? (
          <PanelError error={documents.error} onRetry={() => void documents.refetch()} title="Documents couldn't load" />
        ) : null}
        {documents.isSuccess && documents.data.length === 0 ? (
          <p className="text-sm text-muted-foreground">No documents yet. Upload a syllabus, notes or a report to start.</p>
        ) : null}
        {documents.isSuccess && documents.data.length > 0 ? (
          <ul className="flex flex-col divide-y rounded-md border">
            {documents.data.map((doc) => (
              <DocumentRow
                key={doc.id}
                document={doc}
                onDeleted={(_requestId, title) => setDeletedTitles((t) => ({ ...t, [doc.id]: title }))}
              />
            ))}
          </ul>
        ) : null}
      </section>
      <DeletionsPanel titles={titles} />
    </div>
  );
}
