"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { EvidenceDrawer, type EvidenceTarget } from "@/components/chat/evidence-drawer";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError, describeError, queryKeys, sendFeedback, unwrap } from "@/lib/api";
import { basis, factTitle, formatWhen, reasonText, versionStatus } from "@/lib/memory";

export function FactDetail({ factId }: { factId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const fact = useQuery({
    queryKey: queryKeys.fact(factId),
    queryFn: () => unwrap(api().GET("/api/v1/memory/facts/{fact_id}", { params: { path: { fact_id: factId } } })),
    retry: false,
  });
  const [value, setValue] = useState("");
  const [note, setNote] = useState("");
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [target, setTarget] = useState<EvidenceTarget | null>(null);
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.fact(factId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.facts });
  };
  const correct = useMutation({
    mutationFn: () =>
      sendFeedback({
        target_type: "fact",
        target_id: factId,
        feedback_type: "correct",
        value: value.trim(),
        note: note.trim() || null,
        expected_row_version: fact.data?.row_version ?? null,
      }),
    onSuccess: () => {
      setValue("");
      setNote("");
      refresh();
    },
  });
  const remove = useMutation({
    mutationFn: () => sendFeedback({ target_type: "fact", target_id: factId, feedback_type: "delete" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.facts });
      router.push("/memory");
    },
  });

  if (fact.isPending) return <Pending label="Loading this fact" />;
  if (fact.isError) {
    if (fact.error instanceof ApiError && fact.error.status === 404) {
      return (
        <div className="flex flex-col gap-3">
          <h1 className="text-2xl font-semibold tracking-tight">Fact not found</h1>
          <p className="text-sm">This fact doesn&apos;t exist or was deleted.</p>
          <Link href="/memory" className="w-fit underline underline-offset-4">Back to Memory</Link>
        </div>
      );
    }
    return <PanelError error={fact.error} onRetry={() => void fact.refetch()} title="This fact couldn't load" />;
  }
  const data = fact.data;
  const versions = [...data.versions].reverse(); // newest first
  const current = data.versions.find((v) => v.claim_status === "current");
  const stale = correct.error instanceof ApiError && correct.error.status === 412;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <Link href="/memory" className="w-fit text-sm underline underline-offset-4">Memory</Link>
        <h1 className="text-2xl font-semibold tracking-tight">{factTitle(data)}</h1>
        {data.group_status === "disputed" ? (
          <p className="text-sm text-warning">Your sources disagree about this. Correct it to settle which is right.</p>
        ) : null}
      </div>
      <section aria-labelledby="now-title" className="flex flex-col gap-2 rounded-md border p-4">
        <h2 id="now-title" className="text-base font-semibold">Now</h2>
        {current ? (
          <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-muted-foreground">Value</dt>
            <dd className="font-medium">{current.value_display}</dd>
            <dt className="text-muted-foreground">How I know</dt>
            <dd>{basis(current)}</dd>
            {current.valid_until ? (
              <>
                <dt className="text-muted-foreground">Valid until</dt>
                <dd>{formatWhen(current.valid_until)}</dd>
              </>
            ) : null}
            {current.stale_after && !current.valid_until ? (
              <>
                <dt className="text-muted-foreground">Check again after</dt>
                <dd>{formatWhen(current.stale_after)}</dd>
              </>
            ) : null}
          </dl>
        ) : (
          <p className="text-sm">No current value: {data.group_status === "disputed" ? "sources disagree" : "its sources changed or were removed"}.</p>
        )}
      </section>
      <section aria-labelledby="history-title" className="flex flex-col gap-2">
        <h2 id="history-title" className="text-base font-semibold">History</h2>
        <ol className="flex flex-col divide-y rounded-md border">
          {versions.map((version) => {
            const status = versionStatus(version);
            return (
              <li key={version.id} className="flex flex-col gap-1 px-4 py-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{version.value_display}</span>
                  <Badge tone={status.tone}>{status.text}</Badge>
                  <span className="text-muted-foreground">
                    {reasonText(version.selection_reason_code)} · {formatWhen(version.evidence_time)}
                  </span>
                </div>
                <p className="text-xs text-muted-foreground">
                  {basis(version)}
                  {version.selection_reason_detail ? ` · “${version.selection_reason_detail}”` : ""}
                </p>
                {version.evidence.map((e) => (
                  <button
                    key={e.evidence_id}
                    type="button"
                    className="w-fit text-left text-xs underline underline-offset-4"
                    onClick={() => setTarget({ kind: "fact_version", ref: version.id, label: `${e.document_title} v${e.version_no}` })}
                  >
                    {e.document_title} (version {e.version_no}): “{e.quote}”
                  </button>
                ))}
              </li>
            );
          })}
        </ol>
      </section>
      <section aria-labelledby="correct-title" className="flex flex-col gap-3 rounded-md border p-4">
        <h2 id="correct-title" className="text-base font-semibold">Correct this</h2>
        <p className="text-sm text-muted-foreground">
          Your value becomes the current one. The history keeps the old value.
        </p>
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (value.trim()) correct.mutate();
          }}
        >
          <div className="flex flex-col gap-1">
            <Label htmlFor="correct-value">Correct value</Label>
            <Input id="correct-value" value={value} onChange={(e) => setValue(e.target.value)} maxLength={500} required />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="correct-note">Note (optional)</Label>
            <Input id="correct-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" disabled={correct.isPending || !value.trim()}>
              {correct.isPending ? "Saving…" : "Save correction"}
            </Button>
            {correct.isSuccess ? <p role="status" className="text-sm">Saved. This is now the current value.</p> : null}
          </div>
          {correct.isError ? (
            <p role="alert" className="text-sm text-destructive">
              {stale ? "This fact changed while you were editing. Review the new value and try again." : describeError(correct.error)}
            </p>
          ) : null}
        </form>
      </section>
      <section aria-labelledby="delete-title" className="flex flex-col gap-2">
        <h2 id="delete-title" className="text-base font-semibold">Delete</h2>
        <Button variant="outline" className="w-fit" onClick={() => setConfirmingDelete(true)} disabled={remove.isPending}>
          Delete this fact
        </Button>
        {remove.isError ? <p role="alert" className="text-sm text-destructive">{describeError(remove.error)}</p> : null}
      </section>
      <AlertDialog open={confirmingDelete} onOpenChange={setConfirmingDelete}>
        <AlertDialogContent>
          <AlertDialogTitle>Delete this fact?</AlertDialogTitle>
          <AlertDialogDescription>
            Autonoetic forgets every version of “{factTitle(data)}” now, and won&apos;t learn it again from your
            documents. The documents themselves stay.
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction onClick={() => remove.mutate()}>Delete</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <EvidenceDrawer target={target} onClose={() => setTarget(null)} />
    </div>
  );
}
