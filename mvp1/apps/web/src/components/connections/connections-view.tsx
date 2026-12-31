"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { ContactsCard } from "@/components/connections/contacts-card";
import { DriveCard } from "@/components/connections/drive-card";
import { GitHubCard } from "@/components/connections/github-card";
import { GmailCard } from "@/components/connections/gmail-card";
import { TasksCard } from "@/components/connections/tasks-card";
import { PanelError, Pending } from "@/components/panel-state";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { SourceTile } from "@/components/memory-ui/source";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { api, queryKeys, unwrap } from "@/lib/api";
import { contactsBusy } from "@/lib/contacts";
import { driveFileView } from "@/lib/drive";
import { GITHUB_RETURN_ERRORS } from "@/lib/github";
import { gmailView } from "@/lib/gmail";
import { tasksBusy } from "@/lib/tasks";

const RETURN_ERRORS: Record<string, string> = {
  validation_failed: "Google didn't grant access, or the sign-in link expired. Try again.",
  precondition_failed:
    "Google didn't grant the access you asked for. Try again and leave the Google Drive, Gmail, Google Tasks or Google Contacts box ticked on Google's screen.",
  service_unavailable: "Google couldn't be reached. Try again in a moment.",
};

function ReturnNotice() {
  const params = useSearchParams();
  const error = params.get("error");
  if (error && params.get("provider") === "github") {
    return (
      <Alert variant="destructive">
        <AlertDescription>{GITHUB_RETURN_ERRORS[error] ?? "Installing the GitHub App didn't work. Try again."}</AlertDescription>
      </Alert>
    );
  }
  if (params.get("github_account_id")) {
    return (
      <Alert>
        <AlertDescription>The GitHub App is installed. Choose the repositories to collect below.</AlertDescription>
      </Alert>
    );
  }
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
          Google access is updated. Choose Drive files with Select files from Google Drive, or Gmail labels, task lists
          and contacts below.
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
    // While a first read, a sync or a deletion is running (Drive, Gmail, Tasks or Contacts), follow it.
    refetchInterval: (query) =>
      query.state.data?.some(
        (c) => c.drive_files.some((f) => driveFileView(f).busy) || gmailView(c.gmail).busy ||
          tasksBusy(c.tasks) ||
          contactsBusy(c.contacts),
      )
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
            Google Drive files, Gmail labels, Google Tasks lists, Google Contacts and GitHub repositories you choose,
            with their sync status. Google Calendar
            is on the{" "}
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
              <SourceTile type="gtasks_list" className="size-11 rounded-xl [&_svg]:size-5" />
              <SourceTile type="contacts" className="size-11 rounded-xl [&_svg]:size-5" />
            </span>
            <div className="flex flex-col gap-1.5">
              <CardTitle>Google Drive, Gmail, Google Tasks and Google Contacts</CardTitle>
              <CardDescription>
                Drive, Gmail, Tasks and Contacts are added to your Google connection, so connect Google first.
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent className="text-sm sm:pl-[14.75rem]">
            <Link href="/calendar" className="font-medium underline underline-offset-4">
              Connect Google on the Calendar screen
            </Link>
            , then come back here to choose Drive files, Gmail labels, task lists and contacts.
          </CardContent>
        </Card>
      ) : null}
      {google.map((connection) => (
        <div key={connection.id} className="flex flex-col gap-6">
          <DriveCard connection={connection} />
          <GmailCard connection={connection} />
          <TasksCard connection={connection} />
          <ContactsCard connection={connection} />
        </div>
      ))}
      {connections.isSuccess ? <GitHubCard /> : null}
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
