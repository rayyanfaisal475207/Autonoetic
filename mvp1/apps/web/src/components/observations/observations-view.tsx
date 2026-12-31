"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";

import { StateBadge } from "@/components/memory-ui/state-badge";
import { TrustMeter } from "@/components/memory-ui/trust-meter";
import { PanelError } from "@/components/panel-state";
import { Alert, AlertDescription } from "@/components/ui/alert";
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
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/states";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, describeError, unwrap } from "@/lib/api";
import { formatWhen } from "@/lib/memory";
import {
  ACTIVE_AT,
  activitySource,
  activityText,
  CONFIDENCE_PARTS,
  type Correction,
  correctionFor,
  fetchObservations,
  inUse,
  NEVER_COLLECTED,
  observationKeys,
  type ObservationRow,
  observationState,
  PART_OF_DAY,
  type Preference,
  preferenceText,
} from "@/lib/observations";

const day = (iso: string) => new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" }).format(new Date(iso));

/** "How sure is this?": the overall confidence and its three stored parts (REQ-4.14-04, -07),
 * the window and the sources, read when opened. */
function HowSure({ row }: { row: ObservationRow }) {
  const [open, setOpen] = useState(false);
  const o = row.observation;
  const detail = useQuery({
    queryKey: observationKeys.detail(o.observation_id),
    queryFn: () => unwrap(api().GET("/api/v1/observations/{observation_id}", { params: { path: { observation_id: o.observation_id } } })),
    enabled: open,
  });
  return (
    <details className="text-sm" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="w-fit cursor-pointer font-medium text-primary">How sure is this?</summary>
      <div className="mt-2 flex flex-col gap-2">
        <p>
          Confidence {o.confidence.toFixed(2)}: used when {ACTIVE_AT.toFixed(2)} or more.
        </p>
        <table className="w-full max-w-sm text-left text-sm">
          <caption className="sr-only">Parts of the confidence</caption>
          <tbody>
            {CONFIDENCE_PARTS.map((part) => (
              <tr key={part.key} className="border-t">
                <th scope="row" className="py-1 pr-4 font-normal text-muted-foreground">
                  {part.label}
                </th>
                <td className="py-1 tabular">{o.confidence_components[part.key].toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="text-muted-foreground">
          Window: {day(o.window_start)} – {day(o.window_end)} · last seen {formatWhen(o.last_reinforced_at)}
        </p>
        {detail.isPending && open ? <Skeleton className="h-8 w-full" /> : null}
        {detail.isError ? <PanelError error={detail.error} onRetry={() => void detail.refetch()} title="The sources couldn't load" /> : null}
        {detail.isSuccess && detail.data.support.length > 0 ? (
          <ul className="flex flex-col gap-1">
            {detail.data.support.map((s) => (
              <li key={s.activity_type} className="flex flex-wrap items-center gap-2">
                <Badge tone="evidence">{activitySource(s.activity_type)}</Badge>
                {s.events} {activityText(s.activity_type)}, {day(s.first_at)} – {day(s.last_at)}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </details>
  );
}

function CorrectForm({ correction, pending, error, onSave, onCancel }: {
  correction: Correction;
  pending: boolean;
  error: unknown;
  onSave: (value: Record<string, string | number>) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const [part, setPart] = useState<string>("morning");
  const [count, setCount] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (correction.kind === "part_of_day") onSave({ part_of_day: part });
    else onSave({ [correction.kind]: Number(count) });
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-3 rounded-lg border bg-surface-sunken p-3">
      {correction.kind === "part_of_day" ? (
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1 text-sm font-medium">What is right? {correction.label}</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {PART_OF_DAY.map((p) => (
              <label key={p.value} className="flex items-center gap-1.5 text-sm">
                <input type="radio" name={`${id}-part`} value={p.value} checked={part === p.value} onChange={() => setPart(p.value)} />
                {p.label}
              </label>
            ))}
          </div>
        </fieldset>
      ) : (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-count`}>What is right? {correction.label}</Label>
          <Input id={`${id}-count`} type="number" required min={0} max={correction.kind === "lead_days" ? 60 : 14} step={1}
            className="w-28" value={count} onChange={(e) => setCount(e.target.value)} />
        </div>
      )}
      <p className="text-small text-muted-foreground">Your answer replaces this pattern. It won&apos;t come back on its own for 30 days.</p>
      {error ? <p role="alert" className="text-sm text-destructive">{describeError(error)}</p> : null}
      <div className="flex gap-2">
        <Button type="submit" size="sm" variant="primary" loading={pending} disabled={pending}>
          Save my preference
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/**
 * One observation (wireframe §22; REQ-4.14-07): a neutral, time-bounded sentence from a
 * template, its state, what it is used for, its support and confidence, and correct, stop or
 * delete. Stopping keeps it listed and unused; deleting removes it and leaves a rule.
 */
function ObservationCard({ row, preference }: { row: ObservationRow; preference: Preference | undefined }) {
  const queryClient = useQueryClient();
  const o = row.observation;
  const titleId = `observation-${o.observation_id}`;
  const state = observationState(row);
  const correction = correctionFor(o.observation_type);
  const [correcting, setCorrecting] = useState(false);
  const [confirm, setConfirm] = useState<"suppress" | "delete" | null>(null);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: observationKeys.all });
  const path = { observation_id: o.observation_id };
  const correct = useMutation({
    mutationFn: (value: Record<string, string | number>) =>
      unwrap(api().POST("/api/v1/observations/{observation_id}/correct", { params: { path }, body: { value } })),
    onSuccess: () => {
      setCorrecting(false);
      refresh();
    },
  });
  const act = useMutation({
    mutationFn: async (action: "suppress" | "delete" | "resume") => {
      if (action === "suppress") return unwrap(api().POST("/api/v1/observations/{observation_id}/suppress", { params: { path } }));
      if (action === "delete") return unwrap(api().POST("/api/v1/observations/{observation_id}/delete", { params: { path } }));
      return unwrap(
        api().DELETE("/api/v1/observations/suppressions/{suppression_id}", { params: { path: { suppression_id: row.suppression_id! } } }),
      );
    },
    onSuccess: () => {
      setConfirm(null);
      refresh();
    },
  });
  return (
    <li>
      <article aria-labelledby={titleId} className="flex flex-col gap-2.5 px-4 py-4">
        <div className="flex flex-wrap items-start gap-2">
          <h3 id={titleId} className="min-w-0 flex-1 text-sm font-medium text-pretty">
            {o.display_text}
          </h3>
          <StateBadge state={state.state}>{state.text}</StateBadge>
        </div>
        {row.subject_title ? <p className="text-small text-muted-foreground">About: {row.subject_title}</p> : null}
        <p className="text-small text-muted-foreground">
          {inUse(row) ? "Used for: planning your sessions and timing suggestions" : "Not used for planning or timing now"}
          {" · "}
          {o.support_count} activities in {o.distinct_periods} of the weeks it covers
        </p>
        <TrustMeter value={o.confidence} label="How sure" />
        {preference ? (
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone="primary">Your correction</Badge>
            {preferenceText(preference)}. Told on {day(preference.updated_at)}.
          </p>
        ) : null}
        {o.reactivation_blocked_until ? (
          <p className="text-small text-muted-foreground">It won&apos;t come back on its own before {day(o.reactivation_blocked_until)}.</p>
        ) : null}
        <HowSure row={row} />
        <div className="flex flex-wrap gap-2">
          {correction && !row.suppressed ? (
            <Button size="sm" variant="outline" aria-expanded={correcting} onClick={() => setCorrecting((v) => !v)}>
              {preference ? "Change my preference" : "That's not right"}
            </Button>
          ) : null}
          {row.suppressed ? (
            <Button size="sm" variant="outline" disabled={act.isPending || !row.suppression_id} onClick={() => act.mutate("resume")}>
              Use it again
            </Button>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => setConfirm("suppress")}>
              Stop using
            </Button>
          )}
          <Button size="sm" variant="ghost" className="text-destructive" onClick={() => setConfirm("delete")}>
            Delete
          </Button>
        </div>
        {correcting && correction ? (
          <CorrectForm correction={correction} pending={correct.isPending} error={correct.error}
            onSave={(value) => correct.mutate(value)} onCancel={() => setCorrecting(false)} />
        ) : null}
        {act.isError ? <p role="alert" className="text-sm text-destructive">{describeError(act.error)}</p> : null}
      </article>
      <AlertDialog open={confirm !== null} onOpenChange={(open) => (open ? null : setConfirm(null))}>
        <AlertDialogContent>
          <AlertDialogTitle>{confirm === "delete" ? "Delete this pattern?" : "Stop using this?"}</AlertDialogTitle>
          <AlertDialogDescription>
            {confirm === "delete"
              ? "It is removed and Autonoetic won't work it out again unless you allow it under Deleted rules."
              : "It stays here but isn't used for planning or timing."}
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction destructive={confirm === "delete"} onClick={() => confirm && act.mutate(confirm)}>
              {confirm === "delete" ? "Delete" : "Stop using"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </li>
  );
}

function ObservationList({ rows, preferences, empty }: { rows: ObservationRow[]; preferences: Map<string, Preference>; empty: string }) {
  if (rows.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <Card className="overflow-hidden">
      <ul className="flex flex-col divide-y">
        {rows.map((r) => (
          <ObservationCard key={r.observation.observation_id} row={r} preference={preferences.get(r.observation.observation_id)} />
        ))}
      </ul>
    </Card>
  );
}

function DeletedRules() {
  const queryClient = useQueryClient();
  const rules = useQuery({
    queryKey: observationKeys.suppressions,
    queryFn: () => unwrap(api().GET("/api/v1/observations/suppressions")),
  });
  const lift = useMutation({
    mutationFn: (id: string) =>
      unwrap(api().DELETE("/api/v1/observations/suppressions/{suppression_id}", { params: { path: { suppression_id: id } } })),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: observationKeys.all }),
  });
  const deleted = (rules.data ?? []).filter((r) => r.mode === "delete");
  return (
    <div className="flex flex-col gap-2">
      {rules.isPending ? <Skeleton className="h-12 w-full" /> : null}
      {rules.isError ? <PanelError error={rules.error} onRetry={() => void rules.refetch()} title="Deleted rules couldn't load" /> : null}
      {rules.isSuccess && deleted.length === 0 ? <p className="text-sm text-muted-foreground">No deleted patterns.</p> : null}
      {deleted.length > 0 ? (
        <Card className="overflow-hidden">
          <ul className="flex flex-col divide-y">
            {deleted.map((r) => (
              <li key={r.suppression_id} className="flex flex-wrap items-center gap-2 px-4 py-3 text-sm">
                <span>
                  {r.observation_type.replaceAll("_", " ")} · deleted {day(r.created_at)}
                </span>
                <Button size="sm" variant="outline" className="ml-auto" disabled={lift.isPending} onClick={() => lift.mutate(r.suppression_id)}>
                  Allow again
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
      {lift.isError ? <p role="alert" className="text-sm text-destructive">{describeError(lift.error)}</p> : null}
    </div>
  );
}

/** The Observations screen (wireframe §22; REQ-4.14-05 to -11): what Autonoetic noticed in the
 * user's connected sources, about the user and their own goals only. */
export function ObservationsView() {
  const observations = useQuery({ queryKey: observationKeys.list, queryFn: fetchObservations });
  const preferences = useQuery({
    queryKey: observationKeys.preferences,
    queryFn: () => unwrap(api().GET("/api/v1/observations/preferences")),
  });
  const byObservation = new Map(
    (preferences.data ?? []).filter((p) => p.observation_id).map((p) => [p.observation_id!, p] as const),
  );
  const rows = (observations.data ?? []).filter((r) => r.observation.status !== "deleted");
  const used = rows.filter(inUse);
  const unused = rows.filter((r) => !inUse(r));
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Observations"
        description="Patterns Autonoetic noticed in your connected sources. You can correct, stop or delete any of them."
      />
      <details className="rounded-lg border bg-card px-4 py-3 text-sm">
        <summary className="w-fit cursor-pointer font-medium">What is never collected or guessed</summary>
        <ul className="mt-2 flex list-disc flex-col gap-1 pl-5 text-muted-foreground">
          {NEVER_COLLECTED.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
      </details>
      {observations.isPending ? (
        <div className="flex flex-col gap-2" aria-hidden>
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-28 w-full" />
        </div>
      ) : null}
      {observations.isError ? (
        <PanelError error={observations.error} onRetry={() => void observations.refetch()} title="Observations couldn't load" />
      ) : null}
      {preferences.isError ? (
        <Alert variant="warning">
          <AlertDescription className="flex flex-wrap items-center gap-2">
            Your corrections couldn&apos;t load, so they aren&apos;t shown here.
            <Button size="sm" variant="outline" onClick={() => void preferences.refetch()}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}
      {observations.isSuccess ? (
        rows.length === 0 ? (
          <EmptyState
            illustration="memory"
            title="No patterns yet"
            description="They need several weeks of activity from your connected sources."
          />
        ) : (
          <Tabs defaultValue="used">
            <TabsList aria-label="Observations by use">
              <TabsTrigger value="used">In use ({used.length})</TabsTrigger>
              <TabsTrigger value="unused">Not used now ({unused.length})</TabsTrigger>
              <TabsTrigger value="deleted">Deleted rules</TabsTrigger>
            </TabsList>
            <TabsContent value="used">
              <ObservationList rows={used} preferences={byObservation} empty="Nothing is in use for planning or timing now." />
            </TabsContent>
            <TabsContent value="unused">
              <ObservationList rows={unused} preferences={byObservation} empty="Every pattern is in use." />
            </TabsContent>
            <TabsContent value="deleted">
              <DeletedRules />
            </TabsContent>
          </Tabs>
        )
      ) : null}
    </div>
  );
}
