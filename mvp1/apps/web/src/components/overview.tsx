"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { PanelError, Pending } from "@/components/panel-state";
import { SuggestionCard } from "@/components/suggestions/suggestion-card";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, fetchMe, queryKeys, unwrap } from "@/lib/api";
import { SECTIONS } from "@/lib/sections";

function ApiStatus() {
  const health = useQuery({
    queryKey: queryKeys.health,
    queryFn: () => unwrap(api().GET("/api/v1/health")),
  });
  if (health.isPending) return <Pending label="Checking the API" />;
  if (health.isError) return <PanelError error={health.error} onRetry={() => void health.refetch()} title="API unreachable" />;
  return (
    <p className="text-sm text-muted-foreground" role="status">
      API {health.data.status} · version {health.data.version} · {health.data.environment}
    </p>
  );
}

export function Overview() {
  const me = useQuery({ queryKey: queryKeys.me, queryFn: fetchMe });
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">
          {me.data ? `Welcome, ${me.data.display_name}` : "Welcome"}
        </h1>
        <ApiStatus />
      </div>
      <SuggestionCard />
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {SECTIONS.map((section) => (
          <li key={section.href}>
            <Link href={section.href} className="block h-full rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
              <Card className="h-full transition-colors hover:bg-accent/50">
                <CardHeader>
                  <CardTitle>{section.label}</CardTitle>
                  <CardDescription>{section.summary}</CardDescription>
                  <p className="text-xs text-muted-foreground">
                    {section.built ? "Available" : `Screens: ${section.epic}`}
                  </p>
                </CardHeader>
              </Card>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
