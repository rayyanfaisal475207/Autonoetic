"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { SourceTile } from "@/components/memory-ui/source";
import { PermissionTable } from "@/components/sources/sources-view";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { SyncHealth } from "@/components/connections/sync-health";
import { api, describeError, queryKeys, unwrap } from "@/lib/api";
import { CONNECTIONS_PATH, rememberReturn } from "@/lib/drive";
import {
  type GitHubConnection,
  type GitHubDisconnectChoice,
  type GitHubInstallation,
  githubBusy,
  githubKey,
  installationProblem,
  permissionText,
  repositoryCounts,
  repositoryView,
} from "@/lib/github";
import { navigateTo } from "@/lib/navigation";

const CHOICES: { value: GitHubDisconnectChoice; label: string; help: string; done: string }[] = [
  {
    value: "stop_collection",
    label: "Stop collection",
    help: "Stop reading the repositories. The records already read stay usable.",
    done: "Collection stopped. The records already read are still used.",
  },
  {
    value: "stop_and_exclude",
    label: "Stop and exclude",
    help: "Stop, keep the records already read, but never use them in answers, suggestions or plans.",
    done: "Collection stopped. The records already read are kept but won't be used.",
  },
  {
    value: "stop_and_delete",
    label: "Stop and delete",
    help: "Stop and delete every record Autonoetic read, then check that none is left. Nothing on GitHub is touched. Its audit log keeps only IDs and hashes of what was deleted, no content.",
    done: "Collection stopped. Deleting the records Autonoetic read.",
  },
];

/** The Connections card for the GitHub App (MVP3 M3-04): install, choose repositories, status. */
export function GitHubCard() {
  const status = useQuery({
    queryKey: githubKey,
    queryFn: () => unwrap(api().GET("/api/v1/connections/github")),
    refetchInterval: (query) => (githubBusy(query.state.data) ? 2000 : false),
    retry: false,
  });
  const install = useMutation({
    mutationFn: async () => {
      const out = await unwrap(api().POST("/api/v1/connections/github/start"));
      rememberReturn(CONNECTIONS_PATH);
      navigateTo(out.authorization_url);
      return out;
    },
  });

  // Not deployed with a GitHub App, or not reachable: the card is not shown.
  if (!status.isSuccess || !status.data.configured) return null;
  const github = status.data;
  const live = github.installations.filter((i) => i.status !== "disconnected");
  const titleId = "github-card";

  return (
    <Card aria-labelledby={titleId}>
      <CardHeader className="flex-row items-start gap-4 border-b bg-surface-sunken/50">
        <SourceTile type="github_repo" className="size-11 rounded-xl [&_svg]:size-5" />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle id={titleId}>GitHub</CardTitle>
            {live.length > 0 ? <Badge tone="good">Installed</Badge> : null}
          </div>
          <CardDescription>
            Autonoetic reads only issues, pull request titles and descriptions, commit messages and times, and
            releases, from the repositories you choose. It never reads code or diffs, and never changes anything on
            GitHub.
          </CardDescription>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-5 pt-5">
        <section
          aria-labelledby={`${titleId}-how`}
          className="flex flex-col gap-2 rounded-lg border-l-2 border-primary/40 bg-surface-sunken p-3 text-sm"
        >
          <h3 id={`${titleId}-how`} className="font-medium">
            How GitHub works here
          </h3>
          <p>{github.consent.text}</p>
          <p className="text-muted-foreground">
            {github.webhooks
              ? "GitHub tells Autonoetic when something changes, and every repository is checked again every 6 hours."
              : "Autonoetic checks for changes every 15 minutes, and checks every repository again every 6 hours."}{" "}
            Consent v{github.consent.version} is recorded for each repository when collection starts.
          </p>
        </section>
        {live.length === 0 ? (
          <div className="flex flex-col gap-3">
            <ol className="ml-5 list-decimal text-sm text-muted-foreground">
              <li>Install the Autonoetic App at GitHub, on the repositories you pick there. It asks for read access only.</li>
              <li>Back here, choose which of those repositories to collect. Nothing is read before you do.</li>
            </ol>
            <div>
              <Button onClick={() => install.mutate()} disabled={install.isPending}>
                {install.isPending ? "Opening GitHub…" : "Install the GitHub App"}
              </Button>
            </div>
          </div>
        ) : null}
        {install.error ? (
          <p role="alert" className="text-sm text-destructive">
            {describeError(install.error)}
          </p>
        ) : null}
        {live.map((installation) => (
          <InstallationPanel
            key={installation.account_id}
            installation={installation}
            onReinstall={() => install.mutate()}
            reinstalling={install.isPending}
          />
        ))}
      </CardContent>
    </Card>
  );
}

function InstallationPanel({
  installation,
  onReinstall,
  reinstalling,
}: {
  installation: GitHubInstallation;
  onReinstall: () => void;
  reinstalling: boolean;
}) {
  const queryClient = useQueryClient();
  const ids = useId();
  const panelId = `github-${installation.account_id}`;
  const chosenNow = installation.repositories.filter((r) => r.collecting).map((r) => r.repository_id);
  const [chosen, setChosen] = useState<number[]>(chosenNow);
  const [disconnecting, setDisconnecting] = useState(false);
  const [choice, setChoice] = useState<GitHubDisconnectChoice>("stop_collection");
  const problem = installationProblem(installation);

  const sources = useQuery({
    queryKey: queryKeys.sources,
    queryFn: () => unwrap(api().GET("/api/v1/sources")),
    enabled: installation.repositories.some((r) => r.source_id !== null),
  });

  const replace = (next: GitHubInstallation) =>
    queryClient.setQueryData<GitHubConnection>(githubKey, (all) =>
      all ? { ...all, installations: all.installations.map((i) => (i.account_id === next.account_id ? next : i)) } : all,
    );
  const path = { params: { path: { account_id: installation.account_id } } };
  const save = useMutation({
    mutationFn: () =>
      unwrap(api().PUT("/api/v1/connections/github/{account_id}/repositories", { ...path, body: { repository_ids: chosen } })),
    onSuccess: (out) => {
      replace(out);
      void queryClient.invalidateQueries({ queryKey: queryKeys.sources });
    },
  });
  const syncNow = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/connections/github/{account_id}/sync", path)),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: githubKey }),
  });
  const disconnect = useMutation({
    mutationFn: (picked: GitHubDisconnectChoice) =>
      unwrap(api().POST("/api/v1/connections/github/{account_id}/disconnect", { ...path, body: { choice: picked } })),
    onSuccess: (out) => {
      replace(out.installation);
      void queryClient.invalidateQueries({ queryKey: queryKeys.sources });
      void queryClient.invalidateQueries({ queryKey: ["people"] });
    },
  });

  const changed = chosen.length !== chosenNow.length || chosen.some((id) => !chosenNow.includes(id));
  const collecting = chosenNow.length > 0;
  const error = save.error ?? syncNow.error ?? disconnect.error;
  const chosenChoice = CHOICES.find((c) => c.value === choice) ?? CHOICES[0]!;

  return (
    <section aria-labelledby={panelId} className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h3 id={panelId} className="font-medium">
          {installation.account_login} · {installation.account_type === "Organization" ? "organization" : "personal account"}
        </h3>
        <p className="text-sm text-muted-foreground">Granted at GitHub: {permissionText(installation.permissions)}</p>
      </div>
      {problem ? (
        <Alert variant="warning">
          <AlertTitle>GitHub needs you</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-3">
            <span>{problem}</span>
            {installation.status === "reauth_required" ? (
              <Button size="sm" onClick={onReinstall} disabled={reinstalling}>
                Install again
              </Button>
            ) : null}
          </AlertDescription>
        </Alert>
      ) : null}

      <fieldset className="flex flex-col gap-2 text-sm">
        <legend className="mb-1 font-medium">Repositories Autonoetic may read</legend>
        {installation.repositories.length === 0 ? (
          <p className="text-muted-foreground">The installation covers no repositories. Add some at GitHub.</p>
        ) : null}
        {installation.repositories.map((repo) => (
          <label key={repo.repository_id} className="flex items-center gap-2">
            <input
              type="checkbox"
              className="size-4 accent-primary"
              checked={chosen.includes(repo.repository_id)}
              disabled={!repo.in_installation && !chosen.includes(repo.repository_id)}
              onChange={(e) =>
                setChosen((c) =>
                  e.target.checked ? [...c, repo.repository_id] : c.filter((id) => id !== repo.repository_id),
                )
              }
            />
            <span className="font-medium">{repo.full_name}</span>
            {repo.private ? <span className="text-muted-foreground">(private)</span> : null}
          </label>
        ))}
      </fieldset>
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => save.mutate()} disabled={!changed || save.isPending}>
          {save.isPending ? "Saving…" : "Save repositories"}
        </Button>
        {collecting ? (
          <Button variant="outline" onClick={() => syncNow.mutate()} disabled={syncNow.isPending}>
            Sync now
          </Button>
        ) : null}
        {installation.repositories.some((r) => r.source_id !== null && r.retained_data === "usable") ? (
          <Button
            variant="outline"
            onClick={() => {
              setChoice("stop_collection");
              disconnect.reset();
              setDisconnecting(true);
            }}
          >
            Disconnect GitHub
          </Button>
        ) : null}
      </div>
      <span role="status" aria-live="polite" className="text-sm text-muted-foreground">
        {save.isSuccess ? "Saved. Reading the chosen repositories now." : null}
        {syncNow.isSuccess ? "Checking for changes now." : null}
        {disconnect.isSuccess ? `${CHOICES.find((c) => c.value === disconnect.variables)?.done ?? ""} ${disconnect.data.note}` : null}
      </span>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {describeError(error)}
        </p>
      ) : null}

      {installation.repositories
        .filter((repo) => repo.source_id !== null)
        .map((repo) => {
          const view = repositoryView(repo);
          const source = sources.data?.find((s) => s.id === repo.source_id);
          const stateId = `${panelId}-${repo.repository_id}`;
          return view ? (
            <section
              key={repo.repository_id}
              aria-labelledby={stateId}
              className="flex flex-col gap-2 rounded-lg bg-surface-sunken p-3 text-sm"
            >
              <h4 id={stateId} className="font-medium">
                {repo.full_name}
              </h4>
              <p className="flex flex-wrap items-center gap-2">
                <Badge tone={view.tone}>{view.text}</Badge>
                <span className="text-muted-foreground">{repositoryCounts(repo)}</span>
              </p>
              {view.detail ? <p className={view.tone === "bad" ? "text-destructive" : "text-muted-foreground"}>{view.detail}</p> : null}
              <SyncHealth sourceId={repo.source_id} sync={repo.sync} />
              {source ? (
                <details className="rounded-md border bg-card">
                  <summary className="cursor-pointer px-3 py-2 font-medium">What {repo.full_name} may be used for</summary>
                  <div className="overflow-x-auto border-t">
                    <PermissionTable source={source} caption={`What ${repo.full_name} may be used for`} />
                  </div>
                </details>
              ) : null}
            </section>
          ) : null;
        })}

      <AlertDialog open={disconnecting} onOpenChange={setDisconnecting}>
        <AlertDialogContent>
          <AlertDialogTitle>Disconnect GitHub?</AlertDialogTitle>
          <AlertDialogDescription>
            Autonoetic stops reading every repository of {installation.account_login}. Choose what happens to the records
            already read. To remove the App itself, uninstall it at GitHub afterwards.
          </AlertDialogDescription>
          <fieldset className="flex flex-col gap-2 text-sm">
            <legend className="sr-only">What happens to the records already read</legend>
            {CHOICES.map((c) => (
              <label key={c.value} className="flex items-start gap-2">
                <input
                  type="radio"
                  name={`${ids}-github-disconnect`}
                  className="mt-0.5 size-4 accent-primary"
                  checked={choice === c.value}
                  onChange={() => setChoice(c.value)}
                />
                <span>
                  <span className="font-medium">{c.label}</span> — {c.help}
                </span>
              </label>
            ))}
          </fieldset>
          {choice === "stop_and_delete" ? (
            <p className="text-sm font-medium text-destructive">This can&apos;t be undone. Collecting again later reads the records afresh.</p>
          ) : null}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction destructive={choice !== "stop_collection"} onClick={() => disconnect.mutate(choice)} disabled={disconnect.isPending}>
              {chosenChoice.label}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
