"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, AtSign, BadgeCheck, GitMerge, Link2, Split, Trash2 } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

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
import { SourceIcon } from "@/components/memory-ui/source";
import { StateBadge } from "@/components/memory-ui/state-badge";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, ApiError, describeError, type PersonDetail as Detail, queryKeys, unwrap } from "@/lib/api";
import { formatWhen } from "@/lib/memory";
import { attributeText, citedText, fetchPerson, historyText, relationText, sourceText } from "@/lib/people";

// The relationship picture loads only on a person page that has relationships (plan §8.6).
const RelationshipGraph = dynamic(() => import("@/components/people/relationship-graph").then((m) => m.RelationshipGraph), {
  ssr: false,
});

/** One person (REQ-4.8-12): aliases with the sources that gave them, cited attributes and
 * relationships, who was merged in, the merge history, Unmerge and Delete. There is no
 * free-form summary of a person (REQ-4.12-14): only what a source states, with its count. */
export function PersonDetail({ entityId }: { entityId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const person = useQuery({ queryKey: queryKeys.person(entityId), queryFn: () => fetchPerson(entityId), retry: false });
  const [deleting, setDeleting] = useState(false);
  const [splitting, setSplitting] = useState<Detail["merged_entities"][number] | null>(null);
  const [done, setDone] = useState<string | null>(null);
  // The button that opened a dialog: focus goes back to it when the dialog closes without
  // acting (the dialogs have no Radix trigger, so Radix alone would leave focus on the page).
  const opener = useRef<HTMLButtonElement | null>(null);
  const returnFocus = (event: Event) => {
    if (opener.current?.isConnected) {
      event.preventDefault();
      opener.current.focus();
    }
  };
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["people"] });
    void queryClient.invalidateQueries({ queryKey: queryKeys.identityReview });
  };
  const unmerge = useMutation({
    mutationFn: (id: string) =>
      unwrap(api().POST("/api/v1/entities/{entity_id}/unmerge", { params: { path: { entity_id: id } } })),
    onSuccess: (row) => {
      refresh();
      void queryClient.invalidateQueries({ queryKey: queryKeys.person(entityId) });
      setDone(`${row.display_name} is a separate person again, with everything they had before the merge.`);
    },
  });
  const remove = useMutation({
    mutationFn: () =>
      unwrap(api().DELETE("/api/v1/entities/{entity_id}", { params: { path: { entity_id: entityId } } })),
    onSuccess: () => {
      refresh();
      router.push("/people");
    },
  });

  if (person.isPending) return <Pending label="Loading this person" />;
  if (person.isError) {
    if (person.error instanceof ApiError && person.error.status === 404) {
      return (
        <div className="flex flex-col items-start gap-3">
          <h1 className="text-h1">Person not found</h1>
          <p className="text-sm text-muted-foreground">This person doesn&apos;t exist or was deleted.</p>
          <Link href="/people" className={buttonVariants({ variant: "outline", size: "sm" })}>
            <ArrowLeft aria-hidden />
            Back to People
          </Link>
        </div>
      );
    }
    return <PanelError error={person.error} onRetry={() => void person.refetch()} title="This person couldn't load" />;
  }
  const data = person.data;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <Link href="/people" className="flex w-fit items-center gap-1 text-caption font-medium tracking-[0.08em] text-muted-foreground uppercase hover:text-foreground">
          <ArrowLeft aria-hidden className="size-3.5" />
          People
        </Link>
        <div className="flex flex-wrap items-center gap-4">
          <Avatar name={data.display_name} size="lg" className="size-16 text-xl" />
          <div className="flex min-w-0 flex-col gap-1">
            <h1 className="flex flex-wrap items-center gap-2 text-h1">
              {data.display_name}
              {data.is_self ? <Badge tone="primary" shape="pill">You</Badge> : null}
            </h1>
            <p className="flex flex-wrap items-center gap-1.5 text-small text-muted-foreground tabular">
              <AtSign aria-hidden className="size-3.5" />
              {data.aliases.length} {data.aliases.length === 1 ? "name or address" : "names and addresses"} · seen in{" "}
              {data.sources.length} {data.sources.length === 1 ? "source" : "sources"}
            </p>
          </div>
        </div>
        {data.redirected_from ? (
          <p className="text-sm text-muted-foreground">
            The person you opened was merged into {data.display_name}.
          </p>
        ) : null}
      </div>
      {done ? <p role="status" className="text-sm">{done}</p> : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start">
      <div className="flex min-w-0 flex-col gap-6">
      <Card aria-labelledby="facts-title">
        <CardHeader className="pb-3">
          <CardTitle id="facts-title">What your sources state</CardTitle>
          <CardDescription>Only what a source says, each with the sources behind it.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
        {data.relationships.length > 0 ? <RelationshipGraph name={data.display_name} relations={data.relationships} /> : null}
        {data.attributes.length === 0 && data.relationships.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing cited about this person yet.</p>
        ) : (
          <ul className="flex flex-col divide-y rounded-lg border">
            {data.relationships.map((r) => (
              <li key={`${r.fact_id}:${r.direction}`} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
                <span className="font-medium text-foreground">{relationText(r)}</span>
                {r.claim_status === "disputed" ? <StateBadge state="conflict" /> : null}
                <Link href={`/memory/${r.fact_id}`} className="ml-auto flex items-center gap-1 text-small text-evidence underline-offset-4 hover:underline">
                  <Link2 aria-hidden className="size-3.5" />
                  {citedText(r.evidence_count)}
                </Link>
              </li>
            ))}
            {data.attributes.map((a) => (
              <li key={a.fact_id} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
                <span className="text-muted-foreground">{attributeText(a)}</span>
                <span className="font-medium">{a.value}</span>
                <Link href={`/memory/${a.fact_id}`} className="ml-auto flex items-center gap-1 text-small text-evidence underline-offset-4 hover:underline">
                  <Link2 aria-hidden className="size-3.5" />
                  {citedText(a.evidence_count)}
                </Link>
              </li>
            ))}
          </ul>
        )}
        </CardContent>
      </Card>

      <Card aria-labelledby="aliases-title">
        <CardHeader className="pb-3">
          <CardTitle id="aliases-title">Known as</CardTitle>
        </CardHeader>
        <CardContent>
        {data.aliases.length === 0 ? (
          <p className="text-sm text-muted-foreground">No names or addresses are kept for this person.</p>
        ) : (
          <ul className="flex flex-col divide-y rounded-lg border">
            {data.aliases.map((a) => (
              <li key={`${a.alias_type}:${a.value}`} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
                <span className="font-medium">{a.value}</span>
                <span className="text-caption text-muted-foreground">{a.alias_type === "email" ? "email" : a.alias_type}</span>
                {a.is_role_account ? <Badge tone="warning">Shared mailbox</Badge> : null}
                {a.verified ? (
                  <Badge tone="good">
                    <BadgeCheck aria-hidden />
                    Confirmed
                  </Badge>
                ) : null}
                <span className="text-small text-muted-foreground sm:ml-auto">
                  from {a.sources.map((s) => `${sourceText(s.source_type)} (${s.count})`).join(", ")}
                </span>
              </li>
            ))}
          </ul>
        )}
        </CardContent>
      </Card>
      </div>

      <div className="flex flex-col gap-6">
      <Card aria-labelledby="sources-title">
        <CardHeader className="pb-3">
          <CardTitle id="sources-title">Seen in</CardTitle>
        </CardHeader>
        <CardContent>
        {data.sources.length === 0 ? (
          <p className="text-sm text-muted-foreground">No current source names this person.</p>
        ) : (
          <ul className="flex flex-col gap-2 text-sm">
            {data.sources.map((s) => (
              <li key={s.item_id} className="flex items-start gap-2">
                <SourceIcon type={s.item_kind} className="mt-0.5" />
                <span>
                  {s.title} <span className="text-muted-foreground">· {s.item_kind.replace(/_/g, " ")}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
        </CardContent>
      </Card>

      <Card aria-labelledby="merged-title">
        <CardHeader className="pb-3">
          <CardTitle id="merged-title">Merged into this person</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
        {data.merged_entities.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nobody has been merged in.</p>
        ) : (
          <ul className="flex flex-col divide-y rounded-lg border">
            {data.merged_entities.map((m) => (
              <li key={m.id} className="flex flex-wrap items-center gap-2 px-3 py-2.5 text-sm">
                <GitMerge aria-hidden className="size-4 text-muted-foreground" />
                <span className="font-medium">{m.display_name}</span>
                <span className="text-caption text-muted-foreground">merged {formatWhen(m.merged_at)}</span>
                <Button size="sm" variant="outline" className="ml-auto" disabled={unmerge.isPending}
                  onClick={(e) => {
                    opener.current = e.currentTarget;
                    setSplitting(m);
                  }}>
                  <Split aria-hidden />
                  Unmerge {m.display_name}
                </Button>
              </li>
            ))}
          </ul>
        )}
        {unmerge.isError ? <p role="alert" className="text-sm text-destructive">{describeError(unmerge.error)}</p> : null}
        </CardContent>
      </Card>

      <Card aria-labelledby="history-title">
        <CardHeader className="pb-3">
          <CardTitle id="history-title">Merge history</CardTitle>
        </CardHeader>
        <CardContent>
        {data.history.length === 0 ? (
          <p className="text-sm text-muted-foreground">No merges yet.</p>
        ) : (
          <ol className="relative flex flex-col gap-3 border-l pl-4 text-sm">
            {data.history.map((h) => (
              <li key={h.id} className="relative before:absolute before:top-1.5 before:-left-[1.3rem] before:size-2 before:rounded-full before:bg-primary/60">
                {historyText(h)} <span className="text-muted-foreground">· {formatWhen(h.created_at)}</span>
              </li>
            ))}
          </ol>
        )}
        </CardContent>
      </Card>

      {!data.is_self ? (
        <Card aria-labelledby="delete-title" className="border-destructive/30">
          <CardHeader className="pb-3">
            <CardTitle id="delete-title">Delete this person</CardTitle>
            <CardDescription>
              Removes the person, everyone merged into them and everything cited about them. Your documents stay.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
          <Button variant="destructive" className="w-fit" disabled={remove.isPending} onClick={(e) => {
            opener.current = e.currentTarget;
            setDeleting(true);
          }}>
            <Trash2 aria-hidden />
            Delete {data.display_name}
          </Button>
          {remove.isError ? <p role="alert" className="text-sm text-destructive">{describeError(remove.error)}</p> : null}
          </CardContent>
        </Card>
      ) : null}
      </div>
      </div>

      <AlertDialog open={splitting !== null} onOpenChange={(open) => (open ? null : setSplitting(null))}>
        <AlertDialogContent onCloseAutoFocus={returnFocus}>
          <AlertDialogTitle>Unmerge {splitting?.display_name}?</AlertDialogTitle>
          <AlertDialogDescription>
            They become a separate person again, with the names, addresses and facts they had before the merge.
            Autonoetic won&apos;t suggest merging these two again.
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep merged</AlertDialogCancel>
            <AlertDialogAction onClick={() => splitting && unmerge.mutate(splitting.id)}>Unmerge</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <AlertDialog open={deleting} onOpenChange={setDeleting}>
        <AlertDialogContent onCloseAutoFocus={returnFocus}>
          <AlertDialogTitle>Delete {data.display_name}?</AlertDialogTitle>
          <AlertDialogDescription>
            Autonoetic forgets this person, their names and addresses, and the facts and commitments about them, and
            won&apos;t learn them again from their email address. The documents that mention them stay. You can&apos;t undo this.
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep</AlertDialogCancel>
            <AlertDialogAction onClick={() => remove.mutate()}>Delete</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
