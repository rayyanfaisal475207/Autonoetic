"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { AcceptTerms } from "@/components/consent/accept-terms";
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
import {
  api,
  type Consent,
  describeError,
  fetchConsents,
  hasActiveProductConsent,
  queryKeys,
  unwrap,
} from "@/lib/api";
import { SOURCE_TYPES } from "@/lib/purposes";

const LABELS: Record<string, string> = {
  product: "Product terms",
  research_participation: "Research participation",
  research_reporting: "Research reporting",
  extension_collection: "Browser extension collection",
};

const IMPACT: Record<string, string> = {
  product:
    "Autonoetic stops using all of your data at once: answers, suggestions and syncing your sources stop. Your account, settings and data stay, and you can accept the terms again later.",
  source:
    "Autonoetic stops using this source's data at once. You can allow it again by selecting the source again.",
};

function day(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value));
}

export function ConsentsPanel() {
  const queryClient = useQueryClient();
  const consents = useQuery({ queryKey: queryKeys.consents, queryFn: fetchConsents });
  // Source names are a nicety: while the product terms are withdrawn /sources answers 403.
  const sources = useQuery({
    queryKey: queryKeys.sources,
    queryFn: () => unwrap(api().GET("/api/v1/sources")),
    retry: false,
  });
  const [pending, setPending] = useState<Consent | null>(null);
  const withdraw = useMutation({
    mutationFn: (id: string) =>
      unwrap(api().POST("/api/v1/consents/{consent_id}/withdraw", { params: { path: { consent_id: id } } })),
    // Eligibility of every source may have changed: reload everything from the API.
    onSuccess: () => queryClient.invalidateQueries(),
  });

  if (consents.isPending) return <Pending label="Loading consents" />;
  if (consents.isError) return <PanelError error={consents.error} onRetry={() => void consents.refetch()} />;

  function label(consent: Consent): string {
    if (consent.consent_type.startsWith("source:")) {
      const id = consent.consent_type.slice("source:".length);
      const source = sources.data?.find((s) => s.id === id);
      if (!source) return "Source";
      const type = SOURCE_TYPES[source.source_type] ?? source.source_type;
      return source.source_type === "upload" ? type : `${type} · ${source.display_name}`;
    }
    return LABELS[consent.consent_type] ?? consent.consent_type;
  }

  const ordered = [...consents.data].sort((a, b) => b.granted_at.localeCompare(a.granted_at));
  return (
    <div className="flex flex-col gap-4">
      {hasActiveProductConsent(consents.data) ? null : <AcceptTerms />}
      <ul className="flex flex-col divide-y rounded-md border">
        {ordered.map((consent) => (
          <li key={consent.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
            <div>
              <p className="flex items-center gap-2 font-medium">
                {label(consent)}
                {consent.withdrawn_at ? <Badge>Withdrawn</Badge> : <Badge tone="good">Active</Badge>}
              </p>
              <p className="text-muted-foreground">
                Version {consent.version} · given {day(consent.granted_at)}
                {consent.withdrawn_at ? ` · withdrawn ${day(consent.withdrawn_at)}` : null}
              </p>
            </div>
            {consent.withdrawn_at ? null : (
              <Button
                variant="outline"
                size="sm"
                aria-label={`Withdraw ${label(consent)}`}
                onClick={() => setPending(consent)}
              >
                Withdraw
              </Button>
            )}
          </li>
        ))}
      </ul>
      {withdraw.isError ? <p role="alert" className="text-sm text-destructive">{describeError(withdraw.error)}</p> : null}
      <AlertDialog open={pending !== null} onOpenChange={(open) => (open ? null : setPending(null))}>
        <AlertDialogContent>
          <AlertDialogTitle>Withdraw {pending ? label(pending).toLowerCase() : "consent"}?</AlertDialogTitle>
          <AlertDialogDescription>
            {pending?.consent_type === "product" ? IMPACT.product : IMPACT.source}
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep</AlertDialogCancel>
            <AlertDialogAction
              destructive
              onClick={() => {
                if (pending) withdraw.mutate(pending.id);
                setPending(null);
              }}
            >
              Withdraw
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
