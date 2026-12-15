"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

import { ConnectionCard, useGoogleRedirect } from "@/components/calendar/connection-card";
import { UpcomingEvents } from "@/components/calendar/upcoming-events";
import { PanelError, Pending } from "@/components/panel-state";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { SourceTile } from "@/components/memory-ui/source";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { ApiError, api, describeError, fetchMe, queryKeys, unwrap } from "@/lib/api";
import { syncView } from "@/lib/calendar";
import { clearReturn, returnTarget } from "@/lib/drive";

const RETURN_ERRORS: Record<string, string> = {
  validation_failed: "Google didn't grant access, or the sign-in link expired. Try connecting again.",
  precondition_failed: "Autonoetic needs both boxes: your calendar list and your events (read-only). Try again and allow both.",
  service_unavailable: "Google couldn't be reached. Try again in a moment.",
};

function ReturnNotice() {
  const params = useSearchParams();
  const router = useRouter();
  // Google returns here; a flow started on Connections (Drive) goes back there.
  const forward = returnTarget(params);
  useEffect(() => {
    if (!forward) return;
    clearReturn();
    router.replace(forward);
  }, [forward, router]);
  const error = params.get("error");
  const connected = params.get("account_id");
  if (forward) return null;
  if (error) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{RETURN_ERRORS[error] ?? "Connecting Google Calendar didn't work. Try again."}</AlertDescription>
      </Alert>
    );
  }
  if (connected) {
    return (
      <Alert>
        <AlertDescription>Google Calendar is connected. Choose which calendars Autonoetic may read.</AlertDescription>
      </Alert>
    );
  }
  return null;
}

function ConnectCard({ again }: { again: boolean }) {
  const connect = useGoogleRedirect();
  const notConfigured = connect.error instanceof ApiError && connect.error.code === "service_unavailable";
  return (
    <Card>
      <CardHeader className="flex-row items-start gap-4">
        <SourceTile type="calendar" className="size-11 rounded-xl [&_svg]:size-5" />
        <div className="flex flex-col gap-1.5">
          <CardTitle>{again ? "Connect another Google account" : "Connect Google Calendar"}</CardTitle>
          <CardDescription>
            Read-only access to your calendar list and events. You choose which calendars are collected; nothing is
            read before you do.
          </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-3 sm:pl-20">
        <Button variant="primary" onClick={() => connect.mutate(undefined)} disabled={connect.isPending}>
          {connect.isPending ? "Opening Google…" : "Connect Google Calendar"}
        </Button>
        {connect.isError ? (
          <p role="alert" className="text-sm text-destructive">
            {notConfigured ? "Google Calendar isn't set up on this server yet." : describeError(connect.error)}
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}

function CalendarScreen() {
  const me = useQuery({ queryKey: queryKeys.me, queryFn: fetchMe });
  const connections = useQuery({
    queryKey: queryKeys.connections,
    queryFn: () => unwrap(api().GET("/api/v1/connections")),
    // While a calendar's first sync or a requested sync is running, follow it.
    refetchInterval: (query) =>
      query.state.data?.some((c) => c.calendars.some((cal) => syncView(cal).busy)) ? 2000 : false,
  });
  // Accounts that came through the Google flow (they have a calendar list).
  const accounts = connections.data?.filter((c) => c.calendars.length > 0) ?? [];
  const timeZone = me.data?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
  const syncedAt = accounts
    .flatMap((a) => a.calendars.map((c) => c.sync?.last_success_at ?? ""))
    .sort()
    .at(-1) ?? "";

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Calendar"
        description="Connect Google Calendar read-only, choose calendars and follow their sync. Changes arrive within 15 minutes, or now with Sync now."
      />
      <ReturnNotice />
      {connections.isPending ? <Pending label="Loading connections" /> : null}
      {connections.isError ? (
        <PanelError error={connections.error} onRetry={() => void connections.refetch()} title="Connections couldn't load" />
      ) : null}
      {connections.isSuccess ? (
        <>
          {accounts.map((connection) => (
            <ConnectionCard key={connection.id} connection={connection} />
          ))}
          {accounts.every((a) => a.status === "disconnected") ? <ConnectCard again={accounts.length > 0} /> : null}
        </>
      ) : null}
      {accounts.some((a) => a.calendars.some((c) => c.selected)) ? (
        <section aria-labelledby="upcoming-title" className="flex flex-col gap-3">
          <h2 id="upcoming-title" className="text-h2">
            Next 7 days
          </h2>
          <UpcomingEvents timeZone={timeZone} syncedAt={syncedAt} />
        </section>
      ) : null}
    </div>
  );
}

export function CalendarView() {
  return (
    <Suspense>
      <CalendarScreen />
    </Suspense>
  );
}
