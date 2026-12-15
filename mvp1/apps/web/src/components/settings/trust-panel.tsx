"use client";

import { useQuery } from "@tanstack/react-query";

import { TrustMeter } from "@/components/memory-ui/trust-meter";
import { PanelError, Pending } from "@/components/panel-state";
import { api, isConsentRequired, queryKeys, type Trust, unwrap } from "@/lib/api";
import { EXPLANATION_TEXT, percent, trendText, trustText, weekLabel } from "@/lib/feedback";

type TrustItem = Trust["explanation_types"][number];

function ExplanationTrust({ item }: { item: TrustItem }) {
  const id = `trust-${item.explanation_type}`;
  const name = EXPLANATION_TEXT[item.explanation_type] ?? item.explanation_type;
  const trend = trendText(item.weeks);
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2 rounded-lg border bg-surface-sunken/50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={id} className="text-sm font-semibold">
          {name}
        </h3>
        <TrustMeter value={item.trust} label="Trust" basis={trustText(item)} />
      </div>
      <p className="text-sm">{trustText(item)}</p>
      {trend ? <p className="text-sm text-muted-foreground">{trend}</p> : null}
      {item.weeks.length ? (
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{name}: trust week by week</caption>
          <thead>
            <tr className="border-b text-muted-foreground">
              <th scope="col" className="py-1 pr-3 font-medium">Week of</th>
              <th scope="col" className="py-1 pr-3 font-medium">Trust</th>
              <th scope="col" className="py-1 pr-3 font-medium">Convincing</th>
              <th scope="col" className="py-1 pr-3 font-medium">Partly</th>
              <th scope="col" className="py-1 font-medium">Not convincing</th>
            </tr>
          </thead>
          <tbody>
            {item.weeks.map((w) => (
              <tr key={w.week} className="border-b last:border-0">
                <th scope="row" className="py-1 pr-3 font-normal">{weekLabel(w.week)}</th>
                <td className="py-1 pr-3">{percent(w.trust)}</td>
                <td className="py-1 pr-3">{w.convincing}</td>
                <td className="py-1 pr-3">{w.partial}</td>
                <td className="py-1">{w.not_convincing}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}

/** How convincing the user found Autonoetic's explanations (MVP2 10, REQ-4.17-09): the trust
 * aggregates the API computes from their convincing ratings, read-only and in words. */
export function TrustPanel() {
  const trust = useQuery({
    queryKey: queryKeys.trust,
    queryFn: () => unwrap(api().GET("/api/v1/feedback/trust")),
    retry: false,
  });
  if (trust.isPending) return <Pending label="Loading trust" />;
  if (trust.isError) {
    if (isConsentRequired(trust.error)) {
      return (
        <p role="status" className="text-sm text-muted-foreground">
          Not shown while the product terms are withdrawn.
        </p>
      );
    }
    return <PanelError error={trust.error} onRetry={() => void trust.refetch()} />;
  }
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {trust.data.explanation_types.map((item) => (
        <ExplanationTrust key={item.explanation_type} item={item} />
      ))}
    </div>
  );
}
