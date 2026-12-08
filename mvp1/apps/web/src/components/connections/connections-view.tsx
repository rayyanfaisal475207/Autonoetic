"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { DriveCard } from "@/components/connections/drive-card";
import { PanelError, Pending } from "@/components/panel-state";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, queryKeys, unwrap } from "@/lib/api";
import { driveFileView } from "@/lib/drive";

const RETURN_ERRORS: Record<string, string> = {
  validation_failed: "Google didn't grant access, or the sign-in link expired. Try again.",
  precondition_failed:
    "Drive access wasn't allowed. To pick files, try again and leave the Google Drive box ticked on Google's screen.",
  service_unavailable: "Google couldn't be reached. Try again in a moment.",
};

function ReturnNotice() {
  const params = useSearchParams();
  const error = params.get("error");
  if (error) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{RETURN_ERRORS[error] ?? "Connecting Google didn't work. Try again."}</AlertDescription>
      </Alert>
    );
  }
  if (params.get("account_id")) {
    return (
      <Alert>
        <AlertDescription>Google access is updated. Choose files with Select files from Google Drive.</AlertDescription>
      </Alert>
    );
  }
  return null;
}

function ConnectionsScreen() {
  const connections = useQuery({
    queryKey: queryKeys.connections,
    queryFn: () => unwrap(api().GET("/api/v1/connections")),
    // While a picked file's first read, a sync or a deletion is running, follow it.
    refetchInterval: (query) =>
      query.state.data?.some((c) => c.drive_files.some((f) => driveFileView(f).busy)) ? 2000 : false,
  });
  const google = connections.data?.filter((c) => c.provider === "google" && c.status !== "disconnected") ?? [];

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Connections</h1>
        <p className="text-sm text-muted-foreground">
          Google Drive files you choose, with their sync status. Google Calendar is on the{" "}
          <Link href="/calendar" className="underline underline-offset-4">
            Calendar
          </Link>{" "}
          screen.
        </p>
      </div>
      <ReturnNotice />
      {connections.isPending ? <Pending label="Loading connections" /> : null}
      {connections.isError ? (
        <PanelError error={connections.error} onRetry={() => void connections.refetch()} title="Connections couldn't load" />
      ) : null}
      {connections.isSuccess && google.length === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>Google Drive</CardTitle>
            <CardDescription>Drive is added to your Google connection, so connect Google first.</CardDescription>
          </CardHeader>
          <CardContent className="text-sm">
            <Link href="/calendar" className="font-medium underline underline-offset-4">
              Connect Google on the Calendar screen
            </Link>
            , then come back here to choose Drive files.
          </CardContent>
        </Card>
      ) : null}
      {google.map((connection) => (
        <DriveCard key={connection.id} connection={connection} />
      ))}
    </div>
  );
}

export function ConnectionsView() {
  return (
    <Suspense>
      <ConnectionsScreen />
    </Suspense>
  );
}
