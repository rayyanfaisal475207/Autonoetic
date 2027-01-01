import type { components } from "@autonoetic/api-client";

import { relative, type Tone } from "@/lib/calendar";

export type GitHubConnection = components["schemas"]["GitHubConnectionOut"];
export type GitHubInstallation = components["schemas"]["GitHubInstallationOut"];
export type GitHubRepository = components["schemas"]["GitHubRepositoryOut"];
export type GitHubDisconnectChoice = components["schemas"]["DisconnectChoiceIn"];

export const githubKey = ["connections", "github"] as const;

export interface RepositoryView {
  text: string;
  tone: Tone;
  /** A first sync, a sync or a deletion is running: the screen follows it. */
  busy: boolean;
  /** Why, and what the user can do. */
  detail: string | null;
}

/** Why a repository's sync is delayed (``SyncStatusOut.error_code``), in the user's words. */
const DELAYS: Record<string, string> = {
  rate_limited: "GitHub asked Autonoetic to slow down. Reading continues on the next sync.",
  timeout: "GitHub didn't answer in time. Retrying on the next sync.",
  cursor_invalid: "Autonoetic reads this repository's records again on the next sync.",
};

/** A repository's state as the API reports it. The user's own choices come first. */
export function repositoryView(repo: GitHubRepository): RepositoryView | null {
  if (repo.source_id === null) return null;
  if (repo.retained_data === "delete_requested" || repo.retained_data === "deleted") {
    return repo.items > 0
      ? { text: "Deleting", tone: "neutral", busy: true, detail: "Removing every record Autonoetic read, and checking that none is left." }
      : { text: "Deleted from Autonoetic", tone: "neutral", busy: false, detail: "The repository on GitHub is untouched." };
  }
  if (repo.retained_data === "excluded") {
    return { text: "Excluded", tone: "neutral", busy: false, detail: "What was read is kept, but never used." };
  }
  if (!repo.in_installation || repo.sync?.error_code === "permission_lost") {
    return {
      text: "GitHub refused access",
      tone: "bad",
      busy: false,
      detail: "The App no longer has access to this repository. Add it to the installation at GitHub to continue. What was read is kept.",
    };
  }
  if (!repo.collecting) {
    return { text: "Not collecting", tone: "neutral", busy: false, detail: "No new changes are read. What was read stays usable." };
  }
  const sync = repo.sync;
  if (!sync) return { text: "First sync pending", tone: "neutral", busy: true, detail: null };
  switch (sync.state) {
    case "up_to_date":
      return { text: "Up to date", tone: "good", busy: false, detail: null };
    case "connected":
      return { text: "First sync pending", tone: "neutral", busy: true, detail: null };
    case "syncing":
      return { text: "Syncing", tone: "neutral", busy: true, detail: null };
    case "reauth_required":
      return { text: "Installation needs you", tone: "warning", busy: false, detail: "Install the App again to continue. What was read is kept." };
    case "delayed":
      return {
        text: "Delayed",
        tone: "warning",
        busy: false,
        detail: DELAYS[sync.error_code ?? ""] ?? "GitHub couldn't be read this time. Retrying on the next sync.",
      };
    case "error":
      return { text: "Sync failed", tone: "bad", busy: false, detail: "Autonoetic tries again at the next sync. If this keeps happening, disconnect and connect again." };
    default:
      return { text: "Status unknown", tone: "neutral", busy: false, detail: null };
  }
}

/** "12 records · synced 3 minutes ago · next check in 12 minutes". Counts, never judgements. */
export function repositoryCounts(repo: GitHubRepository, now: Date = new Date()): string {
  const parts = [`${repo.items} ${repo.items === 1 ? "record" : "records"}`];
  const synced = relative(repo.sync?.last_success_at, now);
  if (synced) parts.push(`synced ${synced}`);
  const next = relative(repo.sync?.next_sync_at, now);
  if (next && repo.collecting) parts.push(`next check ${next}`);
  return parts.join(" · ");
}

/** How the installation's state reads, or null when all is well. */
export function installationProblem(installation: GitHubInstallation): string | null {
  if (installation.status === "disconnected") return null;
  if (installation.suspended) return "The App is suspended at GitHub. Nothing is read until it is unsuspended.";
  if (installation.status === "reauth_required") {
    return installation.error_code === "installation_removed"
      ? "The App was uninstalled at GitHub. Install it again to continue. What was read is kept."
      : "GitHub refused the App's access. Install it again to continue. What was read is kept.";
  }
  return null;
}

/** The permissions GitHub granted, in words ("Issues: read · Metadata: read"). */
export function permissionText(permissions: Record<string, string>): string {
  return Object.entries(permissions)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([name, level]) => `${name.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}: ${level}`)
    .join(" · ");
}

export function githubBusy(connection: GitHubConnection | undefined): boolean {
  return (
    connection?.installations.some((i) => i.repositories.some((r) => repositoryView(r)?.busy ?? false)) ?? false
  );
}

/** Problem codes the install callback returns with ``?error=``. */
export const GITHUB_RETURN_ERRORS: Record<string, string> = {
  validation_failed: "The install link expired or was used already. Try again.",
  precondition_failed:
    "GitHub granted more than read access, or the installation isn't yours. Install the App with read-only permissions.",
  service_unavailable: "GitHub couldn't be reached. Try again in a moment.",
};
