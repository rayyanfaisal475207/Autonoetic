"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { DeletionsPanel } from "@/components/documents/deletions-panel";
import { DocumentRow } from "@/components/documents/document-row";
import { UploadPanel } from "@/components/documents/upload-panel";
import { PanelError } from "@/components/panel-state";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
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
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Documents"
        description="Files Autonoetic reads and cites. Replacing a file keeps older versions for history questions; deleting removes every version, and Autonoetic checks that none is left."
      />
      <UploadPanel documents={documents.data} />
      <section aria-labelledby="documents-title" className="flex flex-col gap-3">
        <h2 id="documents-title" className="text-h2">
          Your documents
          {documents.data?.length ? (
            <span className="ml-2 text-sm font-normal text-muted-foreground tabular">{documents.data.length}</span>
          ) : null}
        </h2>
        {documents.isPending ? (
          <div className="flex flex-col gap-2" aria-hidden>
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-16 w-full" />
            ))}
          </div>
        ) : null}
        {documents.isError ? (
          <PanelError error={documents.error} onRetry={() => void documents.refetch()} title="Documents couldn't load" />
        ) : null}
        {documents.isSuccess && documents.data.length === 0 ? (
          <EmptyState
            compact
            illustration="documents"
            description="No documents yet. Upload a syllabus, notes or a report to start."
          />
        ) : null}
        {documents.isSuccess && documents.data.length > 0 ? (
          <Card className="overflow-hidden">
          <ul className="flex flex-col divide-y">
            {documents.data.map((doc) => (
              <DocumentRow
                key={doc.id}
                document={doc}
                onDeleted={(_requestId, title) => setDeletedTitles((t) => ({ ...t, [doc.id]: title }))}
              />
            ))}
          </ul>
          </Card>
        ) : null}
      </section>
      <DeletionsPanel titles={titles} />
    </div>
  );
}
