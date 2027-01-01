"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, Pencil, Pin, PinOff, Quote, ShieldAlert, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PrepareMe } from "@/components/briefs/prepare-me";
import { EvidenceDrawer, type EvidenceTarget } from "@/components/chat/evidence-drawer";
import { InfoTypeBadge } from "@/components/memory/info-type";
import { versionState } from "@/components/memory-ui/fact-state";
import { StateBadge } from "@/components/memory-ui/state-badge";
import { TimeRail } from "@/components/memory-ui/time-rail";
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
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError, describeError, queryKeys, sendFeedback, unwrap } from "@/lib/api";
import { basis, factTitle, formatWhen, infoTypeLabel, isUncertain, reasonText } from "@/lib/memory";

function changedWhileOpen(error: unknown): boolean {
  return error instanceof ApiError && error.status === 412;
}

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
  // When the corrected value holds (REQ-4.11-03): dates in the user's zone, both optional.
  const [validFrom, setValidFrom] = useState("");
  const [validUntil, setValidUntil] = useState("");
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
        ...(validFrom ? { valid_from: new Date(`${validFrom}T00:00:00`).toISOString() } : {}),
        ...(validUntil ? { valid_until: new Date(`${validUntil}T23:59:59`).toISOString() } : {}),
        expected_row_version: fact.data?.row_version ?? null,
      }),
    onSuccess: () => {
      setValue("");
      setNote("");
      setValidFrom("");
      setValidUntil("");
      refresh();
    },
  });
  // If-Match: refuse to act on a version of the fact the user has not seen (412).
  const ifMatch = () => ({ "if-match": `"${fact.data?.row_version ?? ""}"` });
  const confirm = useMutation({
    mutationFn: (versionId?: string) =>
      unwrap(
        api().POST("/api/v1/memory/facts/{fact_id}/confirm", {
          params: { path: { fact_id: factId }, header: ifMatch() },
          body: versionId ? { version_id: versionId } : null,
        }),
      ),
    onSuccess: refresh,
    onError: refresh,
  });
  const pin = useMutation({
    mutationFn: (pinned: boolean) =>
      unwrap(
        pinned
          ? api().POST("/api/v1/memory/facts/{fact_id}/pin", { params: { path: { fact_id: factId }, header: ifMatch() } })
          : api().POST("/api/v1/memory/facts/{fact_id}/unpin", { params: { path: { fact_id: factId }, header: ifMatch() } }),
      ),
    onSuccess: refresh,
    onError: refresh,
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
        <div className="flex flex-col items-start gap-3">
          <h1 className="text-h1">Fact not found</h1>
          <p className="text-sm text-muted-foreground">This fact doesn&apos;t exist or was deleted.</p>
          <Link href="/memory" className={buttonVariants({ variant: "outline", size: "sm" })}>
            <ArrowLeft aria-hidden />
            Back to Memory
          </Link>
        </div>
      );
    }
    return <PanelError error={fact.error} onRetry={() => void fact.refetch()} title="This fact couldn't load" />;
  }
  const data = fact.data;
  const versions = [...data.versions].reverse(); // newest first
  const current = data.versions.find((v) => v.claim_status === "current");
  const stale = changedWhileOpen(correct.error);
  const kind = current ? infoTypeLabel(current.info_type) : null;
  const confirmedNow = current?.verification === "user_confirmed";
  const chooseOne = !current && data.versions.some((v) => v.claim_status === "disputed");

  const nowState = current ? versionState(current) : null;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <Link
          href="/memory"
          className="flex w-fit items-center gap-1 text-caption font-medium tracking-[0.08em] text-muted-foreground uppercase hover:text-foreground"
        >
          <ArrowLeft aria-hidden className="size-3.5" />
          Memory
        </Link>
        <h1 className="text-h1 text-balance">{factTitle(data)}</h1>
        {data.subject.entity_type === "project" ? (
          <div>
            <PrepareMe projectId={data.subject.id} label={`Prepare me for ${data.subject.name}`} />
          </div>
        ) : null}
        {data.group_status === "disputed" ? (
          <p className="flex w-fit items-center gap-2 rounded-lg bg-state-conflict-soft px-3 py-2 text-sm text-foreground">
            <ShieldAlert aria-hidden className="size-4 shrink-0 text-state-conflict" />
            Your sources disagree about this. Confirm the value that is right, or correct it.
          </p>
        ) : null}
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start">
        <div className="flex min-w-0 flex-col gap-6">
          <Card aria-labelledby="now-title" className="overflow-hidden">
            <div className="flex flex-col gap-3 border-b bg-surface-sunken/60 p-5">
              <h2 id="now-title" className="text-caption font-semibold tracking-[0.08em] text-muted-foreground uppercase">
                Now
              </h2>
              {current ? (
                <div className="flex flex-wrap items-center gap-3">
                  <p className="font-serif text-[1.625rem] leading-tight font-semibold text-foreground">
                    <span className="sr-only">Value: </span>
                    {current.value_display}
                  </p>
                  {nowState ? <StateBadge state={nowState.state}>{nowState.text}</StateBadge> : null}
                </div>
              ) : (
                <p className="text-sm">No current value: {data.group_status === "disputed" ? "sources disagree" : "its sources changed or were removed"}.</p>
              )}
            </div>
            {current ? (
              <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 p-5 text-sm">
                <dt className="text-muted-foreground">Kind</dt>
                <dd>{kind ? `${kind.label}: ${kind.hint.charAt(0).toLowerCase()}${kind.hint.slice(1)}` : "Unknown"}</dd>
                <dt className="text-muted-foreground">How I know</dt>
                <dd>{basis(current)}</dd>
                <dt className="text-muted-foreground">Certainty</dt>
                <dd>
                  {confirmedNow
                    ? "Confirmed by you"
                    : isUncertain(current)
                      ? `Uncertain (${Math.round(current.confidence * 100)}% confident)`
                      : `${Math.round(current.confidence * 100)}% confident`}
                </dd>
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
            ) : null}
          </Card>
          <Card aria-labelledby="history-title">
            <CardHeader className="pb-4">
              <CardTitle id="history-title">History</CardTitle>
              <CardDescription>Every value this fact has had, newest first, each with the source it came from.</CardDescription>
            </CardHeader>
            <CardContent>
              <TimeRail
                label="Versions of this fact"
                items={versions.map((version) => {
                  const state = versionState(version);
                  return {
                    id: version.id,
                    value: version.value_display,
                    state: state.state,
                    stateText: state.text,
                    when: (
                      <>
                        {reasonText(version.selection_reason_code)} · {formatWhen(version.evidence_time)}
                      </>
                    ),
                    meta: (
                      <span className="flex flex-wrap items-center gap-1.5">
                        <InfoTypeBadge infoType={version.info_type} />
                        {isUncertain(version) && version.claim_status !== "superseded" ? <Badge tone="warning">Uncertain</Badge> : null}
                        <span>
                          {basis(version)}
                          {version.selection_reason_detail ? ` · “${version.selection_reason_detail}”` : ""}
                        </span>
                      </span>
                    ),
                    children: (
                      <div className="mt-1 flex flex-col gap-2">
                        {version.evidence.map((e) => (
                          <button
                            key={e.evidence_id}
                            type="button"
                            className="flex w-full flex-col gap-1 rounded-md border-l-2 border-evidence/50 bg-surface-sunken px-3 py-2 text-left transition-colors hover:border-evidence hover:bg-evidence-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                            onClick={() => setTarget({ kind: "fact_version", ref: version.id, label: `${e.document_title} v${e.version_no}` })}
                          >
                            <span className="flex items-center gap-1.5 text-caption font-medium text-evidence">
                              <Quote aria-hidden className="size-3.5" />
                              {e.document_title} (version {e.version_no}):
                            </span>
                            <span className="font-serif text-[0.875rem] leading-snug text-foreground">“{e.quote}”</span>
                          </button>
                        ))}
                        {chooseOne && version.claim_status === "disputed" ? (
                          <Button
                            size="sm"
                            variant="outline"
                            className="w-fit"
                            aria-label={`Confirm ${version.value_display} is right`}
                            onClick={() => confirm.mutate(version.id)}
                            disabled={confirm.isPending}
                          >
                            <Check aria-hidden />
                            This one is right
                          </Button>
                        ) : null}
                      </div>
                    ),
                  };
                })}
              />
            </CardContent>
          </Card>
        </div>
        <div className="flex flex-col gap-4 lg:sticky lg:top-20">
          <Card aria-labelledby="keep-title">
            <CardHeader className="pb-3">
              <CardTitle id="keep-title">Keep this</CardTitle>
              <CardDescription>
                Confirming tells Autonoetic the value is right, so later documents can only question it, never quietly
                replace it. Pinning keeps this memory until you unpin or delete it.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              <div className="flex flex-wrap items-center gap-2">
                {current && !confirmedNow ? (
                  <Button variant="primary" onClick={() => confirm.mutate(undefined)} disabled={confirm.isPending}>
                    <Check aria-hidden />
                    {confirm.isPending ? "Confirming…" : "Confirm it's right"}
                  </Button>
                ) : null}
                <Button
                  variant="outline"
                  aria-pressed={data.pinned}
                  onClick={() => pin.mutate(!data.pinned)}
                  disabled={pin.isPending}
                >
                  {data.pinned ? <PinOff aria-hidden /> : <Pin aria-hidden />}
                  {data.pinned ? "Unpin" : "Pin"}
                </Button>
              </div>
              {confirmedNow ? (
                <p className="flex items-center gap-1.5 text-sm">
                  <Check aria-hidden className="size-4 text-state-current" />
                  You confirmed this value.
                </p>
              ) : null}
              {data.pinned ? (
                <p className="text-sm text-muted-foreground">Pinned{data.pinned_at ? ` since ${formatWhen(data.pinned_at)}` : ""}.</p>
              ) : null}
              {confirm.isError || pin.isError ? (
                <p role="alert" className="text-sm text-destructive">
                  {changedWhileOpen(confirm.error) || changedWhileOpen(pin.error)
                    ? "This fact changed while you were looking at it. Review it and try again."
                    : describeError(confirm.error ?? pin.error)}
                </p>
              ) : null}
            </CardContent>
          </Card>
          <Card aria-labelledby="correct-title">
            <CardHeader className="pb-3">
              <CardTitle id="correct-title" className="flex items-center gap-2">
                <Pencil aria-hidden className="size-4 text-muted-foreground" />
                Correct this
              </CardTitle>
              <CardDescription>Your value becomes the current one. The history keeps the old value.</CardDescription>
            </CardHeader>
            <CardContent>
              <form
                className="flex flex-col gap-3"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (value.trim()) correct.mutate();
                }}
              >
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="correct-value">Correct value</Label>
                  <Input id="correct-value" value={value} onChange={(e) => setValue(e.target.value)} maxLength={500} required />
                </div>
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="correct-note">Note (optional)</Label>
                  <Input id="correct-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
                </div>
                <fieldset className="grid gap-3 sm:grid-cols-2">
                  <legend className="mb-1.5 text-sm font-medium">When it holds (optional)</legend>
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor="correct-from">From</Label>
                    <Input id="correct-from" type="date" value={validFrom} onChange={(e) => setValidFrom(e.target.value)} />
                  </div>
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor="correct-until">Until</Label>
                    <Input
                      id="correct-until"
                      type="date"
                      value={validUntil}
                      min={validFrom || undefined}
                      onChange={(e) => setValidUntil(e.target.value)}
                    />
                  </div>
                </fieldset>
                <div className="flex flex-wrap items-center gap-3">
                  <Button type="submit" disabled={correct.isPending || !value.trim() || (!!validFrom && !!validUntil && validUntil < validFrom)}>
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
            </CardContent>
          </Card>
          <Card aria-labelledby="delete-title" className="border-destructive/30">
            <CardHeader className="pb-3">
              <CardTitle id="delete-title">Delete</CardTitle>
              <CardDescription>Forget every version of this fact. It won&apos;t be learned again from the same evidence.</CardDescription>
            </CardHeader>
            <CardContent>
              <Button variant="destructive" className="w-fit" onClick={() => setConfirmingDelete(true)} disabled={remove.isPending}>
                <Trash2 aria-hidden />
                Delete this fact
              </Button>
              {remove.isError ? <p role="alert" className="mt-2 text-sm text-destructive">{describeError(remove.error)}</p> : null}
            </CardContent>
          </Card>
        </div>
      </div>
      <AlertDialog open={confirmingDelete} onOpenChange={setConfirmingDelete}>
        <AlertDialogContent>
          <AlertDialogTitle>Delete this fact?</AlertDialogTitle>
          <AlertDialogDescription>
            Autonoetic forgets every version of “{factTitle(data)}” now, and won&apos;t learn it again from your
            documents. The documents themselves stay. You can&apos;t undo this.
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
