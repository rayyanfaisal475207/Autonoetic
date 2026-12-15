"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, ApiError, describeError, type PersonDetail as Detail, queryKeys, unwrap } from "@/lib/api";
import { formatWhen } from "@/lib/memory";
import { attributeText, citedText, fetchPerson, historyText, relationText, sourceText } from "@/lib/people";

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
        <div className="flex flex-col gap-3">
          <h1 className="text-2xl font-semibold tracking-tight">Person not found</h1>
          <p className="text-sm">This person doesn&apos;t exist or was deleted.</p>
          <Link href="/people" className="w-fit underline underline-offset-4">Back to People</Link>
        </div>
      );
    }
    return <PanelError error={person.error} onRetry={() => void person.refetch()} title="This person couldn't load" />;
  }
  const data = person.data;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <Link href="/people" className="w-fit text-sm underline underline-offset-4">People</Link>
        <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold tracking-tight">
          {data.display_name}
          {data.is_self ? <Badge>You</Badge> : null}
        </h1>
        {data.redirected_from ? (
          <p className="text-sm text-muted-foreground">
            The person you opened was merged into {data.display_name}.
          </p>
        ) : null}
      </div>
      {done ? <p role="status" className="text-sm">{done}</p> : null}

      <section aria-labelledby="aliases-title" className="flex flex-col gap-2">
        <h2 id="aliases-title" className="text-base font-semibold">Known as</h2>
        {data.aliases.length === 0 ? (
          <p className="text-sm text-muted-foreground">No names or addresses are kept for this person.</p>
        ) : (
          <ul className="flex flex-col divide-y rounded-md border">
            {data.aliases.map((a) => (
              <li key={`${a.alias_type}:${a.value}`} className="flex flex-wrap items-center gap-2 px-4 py-2 text-sm">
                <span className="font-medium">{a.value}</span>
                <span className="text-muted-foreground">{a.alias_type === "email" ? "email" : a.alias_type}</span>
                {a.is_role_account ? <Badge tone="warning">Shared mailbox</Badge> : null}
                {a.verified ? <Badge>Confirmed</Badge> : null}
                <span className="text-muted-foreground">
                  from {a.sources.map((s) => `${sourceText(s.source_type)} (${s.count})`).join(", ")}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="facts-title" className="flex flex-col gap-2">
        <h2 id="facts-title" className="text-base font-semibold">What your sources state</h2>
        {data.attributes.length === 0 && data.relationships.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing cited about this person yet.</p>
        ) : (
          <ul className="flex flex-col divide-y rounded-md border">
            {data.relationships.map((r) => (
              <li key={`${r.fact_id}:${r.direction}`} className="flex flex-wrap items-center gap-2 px-4 py-2 text-sm">
                <span>{relationText(r)}</span>
                {r.claim_status === "disputed" ? <Badge tone="warning">Sources disagree</Badge> : null}
                <Link href={`/memory/${r.fact_id}`} className="text-muted-foreground underline underline-offset-4">
                  {citedText(r.evidence_count)}
                </Link>
              </li>
            ))}
            {data.attributes.map((a) => (
              <li key={a.fact_id} className="flex flex-wrap items-center gap-2 px-4 py-2 text-sm">
                <span className="text-muted-foreground">{attributeText(a)}</span>
                <span className="font-medium">{a.value}</span>
                <Link href={`/memory/${a.fact_id}`} className="text-muted-foreground underline underline-offset-4">
                  {citedText(a.evidence_count)}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="sources-title" className="flex flex-col gap-2">
        <h2 id="sources-title" className="text-base font-semibold">Seen in</h2>
        {data.sources.length === 0 ? (
          <p className="text-sm text-muted-foreground">No current source names this person.</p>
        ) : (
          <ul className="flex flex-col gap-1 text-sm">
            {data.sources.map((s) => (
              <li key={s.item_id}>
                {s.title} <span className="text-muted-foreground">· {s.item_kind.replace(/_/g, " ")}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="merged-title" className="flex flex-col gap-2">
        <h2 id="merged-title" className="text-base font-semibold">Merged into this person</h2>
        {data.merged_entities.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nobody has been merged in.</p>
        ) : (
          <ul className="flex flex-col divide-y rounded-md border">
            {data.merged_entities.map((m) => (
              <li key={m.id} className="flex flex-wrap items-center gap-2 px-4 py-2 text-sm">
                <span className="font-medium">{m.display_name}</span>
                <span className="text-muted-foreground">merged {formatWhen(m.merged_at)}</span>
                <Button size="sm" variant="outline" className="ml-auto" disabled={unmerge.isPending}
                  onClick={(e) => {
                    opener.current = e.currentTarget;
                    setSplitting(m);
                  }}>
                  Unmerge {m.display_name}
                </Button>
              </li>
            ))}
          </ul>
        )}
        {unmerge.isError ? <p role="alert" className="text-sm text-destructive">{describeError(unmerge.error)}</p> : null}
      </section>

      <section aria-labelledby="history-title" className="flex flex-col gap-2">
        <h2 id="history-title" className="text-base font-semibold">Merge history</h2>
        {data.history.length === 0 ? (
          <p className="text-sm text-muted-foreground">No merges yet.</p>
        ) : (
          <ol className="flex flex-col gap-1 text-sm">
            {data.history.map((h) => (
              <li key={h.id}>
                {historyText(h)} <span className="text-muted-foreground">· {formatWhen(h.created_at)}</span>
              </li>
            ))}
          </ol>
        )}
      </section>

      {!data.is_self ? (
        <section aria-labelledby="delete-title" className="flex flex-col gap-2 rounded-md border p-4">
          <h2 id="delete-title" className="text-base font-semibold">Delete this person</h2>
          <p className="text-sm">
            Removes the person, everyone merged into them and everything cited about them. Your documents stay.
          </p>
          <Button variant="destructive" className="w-fit" disabled={remove.isPending} onClick={(e) => {
            opener.current = e.currentTarget;
            setDeleting(true);
          }}>
            Delete {data.display_name}
          </Button>
          {remove.isError ? <p role="alert" className="text-sm text-destructive">{describeError(remove.error)}</p> : null}
        </section>
      ) : null}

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
            won&apos;t learn them again from their email address. The documents that mention them stay.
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
