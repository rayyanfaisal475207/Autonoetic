"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { DriveCard } from "@/components/connections/drive-card";
import { GmailCard } from "@/components/connections/gmail-card";
import { PanelError, Pending } from "@/components/panel-state";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { SourceTile } from "@/components/memory-ui/source";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { api, queryKeys, unwrap } from "@/lib/api";
import { driveFileView } from "@/lib/drive";
import { gmailView } from "@/lib/gmail";

const RETURN_ERRORS: Record<string, string> = {
  validation_failed: "Google didn't grant access, or the sign-in link expired. Try again.",
  precondition_failed:
    "Google didn't grant the access you asked for. Try again and leave the Google Drive or Gmail box ticked on Google's screen.",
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
        <AlertDescription>
          Google access is updated. Choose Drive files with Select files from Google Drive, or Gmail labels below.
        </AlertDescription>
      </Alert>
    );
  }
  return null;
}

function ConnectionsScreen() {
  const connections = useQuery({
    queryKey: queryKeys.connections,
    queryFn: () => unwrap(api().GET("/api/v1/connections")),
    // While a first read, a sync or a deletion is running (Drive or Gmail), follow it.
    refetchInterval: (query) =>
      query.state.data?.some((c) => c.drive_files.some((f) => driveFileView(f).busy) || gmailView(c.gmail).busy)
        ? 2000
        : false,
  });
  const google = connections.data?.filter((c) => c.provider === "google" && c.status !== "disconnected") ?? [];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Connections"
        description={
          <>
            Google Drive files and Gmail labels you choose, with their sync status. Google Calendar is on the{" "}
            <Link href="/calendar" className="font-medium text-primary underline-offset-4 hover:underline">
              Calendar
            </Link>{" "}
            screen.
          </>
        }
      />
      <ReturnNotice />
      {connections.isPending ? <Pending label="Loading connections" /> : null}
      {connections.isError ? (
        <PanelError error={connections.error} onRetry={() => void connections.refetch()} title="Connections couldn't load" />
      ) : null}
      {connections.isSuccess && google.length === 0 ? (
        <Card>
          <CardHeader className="flex-row items-start gap-4">
            <span className="flex shrink-0 gap-1.5">
              <SourceTile type="drive" className="size-11 rounded-xl [&_svg]:size-5" />
              <SourceTile type="email" className="size-11 rounded-xl [&_svg]:size-5" />
            </span>
            <div className="flex flex-col gap-1.5">
              <CardTitle>Google Drive and Gmail</CardTitle>
              <CardDescription>Drive and Gmail are added to your Google connection, so connect Google first.</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="text-sm sm:pl-[8.5rem]">
            <Link href="/calendar" className="font-medium underline underline-offset-4">
              Connect Google on the Calendar screen
            </Link>
            , then come back here to choose Drive files and Gmail labels.
          </CardContent>
        </Card>
      ) : null}
      {google.map((connection) => (
        <div key={connection.id} className="flex flex-col gap-6">
          <DriveCard connection={connection} />
          <GmailCard connection={connection} />
        </div>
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
