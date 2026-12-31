import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { GitHubConnection, GitHubInstallation, GitHubRepository } from "@/lib/github";
import { installationProblem, permissionText, repositoryCounts, repositoryView } from "@/lib/github";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery, search } from "@/test/render";

import { ConnectionsView } from "./connections-view";

const navigateTo = vi.fn();
vi.mock("@/lib/navigation", () => ({ navigateTo: (url: string) => navigateTo(url) }));

const CONSENT = "Autonoetic reads issues, pull request titles and descriptions, commit messages and releases.";

function repo(overrides: Partial<GitHubRepository> = {}): GitHubRepository {
  return {
    repository_id: 6100001,
    full_name: "acme-labs/web-portal",
    private: false,
    in_installation: true,
    source_id: null,
    collecting: false,
    retained_data: null,
    items: 0,
    sync: null,
    ...overrides,
  };
}

const UP_TO_DATE = {
  state: "up_to_date",
  error_code: null,
  last_success_at: new Date(Date.now() - 3 * 60_000).toISOString(),
  last_attempt_at: null,
  next_sync_at: new Date(Date.now() + 12 * 60_000).toISOString(),
  events: 0,
};

function installation(repositories: GitHubRepository[], overrides: Partial<GitHubInstallation> = {}): GitHubInstallation {
  return {
    account_id: "gh1",
    account_login: "acme-labs",
    account_type: "Organization",
    repository_selection: "selected",
    permissions: { metadata: "read", issues: "read", pull_requests: "read", contents: "read" },
    suspended: false,
    status: "connected",
    error_code: null,
    repositories,
    ...overrides,
  };
}

function github(installations: GitHubInstallation[], overrides: Partial<GitHubConnection> = {}): GitHubConnection {
  return {
    configured: true,
    webhooks: false,
    consent: { version: "github-v1", text: CONSENT },
    installations,
    ...overrides,
  };
}

const BASE = {
  "GET /api/v1/connections": { status: 200, body: [] },
};

function card(): HTMLElement {
  return screen.getByRole("heading", { name: "GitHub" }).closest("[aria-labelledby]") as HTMLElement;
}

beforeEach(() => {
  navigateTo.mockReset();
  search.value = new URLSearchParams();
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Connections: GitHub", () => {
  it("is hidden when the deployment has no GitHub App", async () => {
    mockApi({ ...BASE, "GET /api/v1/connections/github": { status: 200, body: github([], { configured: false }) } });
    renderWithQuery(<ConnectionsView />);
    await screen.findByRole("heading", { name: "Google Drive, Gmail, Google Tasks and Google Contacts" });
    expect(screen.queryByRole("heading", { name: "GitHub" })).not.toBeInTheDocument();
  });

  it("shows what is read before installing, and installs at GitHub", async () => {
    const calls = mockApi({
      ...BASE,
      "GET /api/v1/connections/github": { status: 200, body: github([]) },
      "POST /api/v1/connections/github/start": { status: 200, body: { authorization_url: "https://github.example/install" } },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const install = await screen.findByRole("button", { name: "Install the GitHub App" });
    expect(within(card()).getByText(CONSENT)).toBeInTheDocument();
    expect(within(card()).getByText(/never reads code or diffs/)).toBeInTheDocument();
    expect(within(card()).getByText(/every 15 minutes/)).toBeInTheDocument();
    await expectAccessible(container);

    await userEvent.click(install);
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("https://github.example/install"));
    expect(calls.find((c) => c.path === "/api/v1/connections/github/start")?.idempotencyKey).toBeTruthy();
    expect(window.sessionStorage.getItem("autonoetic.oauth-return")).toBe("/connections");
  });

  it("reads nothing until repositories are chosen, then saves the choice", async () => {
    let current = github([installation([repo()])]);
    const after = installation([repo({ source_id: "s-gh", collecting: true, retained_data: "usable" })]);
    const calls = mockApi({
      ...BASE,
      "GET /api/v1/connections/github": () => ({ status: 200, body: current }),
      "GET /api/v1/sources": { status: 200, body: [] },
      "PUT /api/v1/connections/github/gh1/repositories": () => {
        current = github([after]);
        return { status: 200, body: after };
      },
    });
    const { container } = renderWithQuery(<ConnectionsView />);
    const box = await screen.findByRole("checkbox", { name: /acme-labs\/web-portal/ });
    expect(box).not.toBeChecked();
    expect(screen.getByText(/Issues: read · Metadata: read/)).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save repositories" });
    expect(save).toBeDisabled();
    await expectAccessible(container);

    await userEvent.click(box);
    await userEvent.click(save);
    expect(await screen.findByText("Saved. Reading the chosen repositories now.")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toEqual({ repository_ids: [6100001] });
    expect(put?.idempotencyKey).toBeTruthy();
    const state = await screen.findByRole("region", { name: "acme-labs/web-portal" });
    expect(within(state).getByText("First sync pending")).toBeInTheDocument();
  });

  it("shows a refused repository and offers three disconnect choices", async () => {
    const lost = repo({
      source_id: "s-gh",
      collecting: true,
      retained_data: "usable",
      in_installation: false,
      items: 7,
      sync: { ...UP_TO_DATE, state: "error", error_code: "permission_lost" },
    });
    const calls = mockApi({
      ...BASE,
      "GET /api/v1/connections/github": { status: 200, body: github([installation([lost])]) },
      "GET /api/v1/sources": { status: 200, body: [] },
      "POST /api/v1/connections/github/gh1/disconnect": {
        status: 200,
        body: { installation: installation([{ ...lost, collecting: false }]), note: "Uninstall the App at GitHub." },
      },
    });
    renderWithQuery(<ConnectionsView />);
    const state = await screen.findByRole("region", { name: "acme-labs/web-portal" });
    expect(within(state).getByText("GitHub refused access")).toBeInTheDocument();
    expect(within(state).getByText(/^7 records/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Disconnect GitHub" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getAllByRole("radio")).toHaveLength(3);
    await userEvent.click(within(dialog).getByRole("radio", { name: /Stop and delete/ }));
    expect(within(dialog).getByText(/can.t be undone/)).toBeInTheDocument();
    await expectAccessible(dialog);
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop and delete" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path === "/api/v1/connections/github/gh1/disconnect")?.body).toEqual({ choice: "stop_and_delete" }),
    );
    expect(await screen.findByText(/Uninstall the App at GitHub/)).toBeInTheDocument();
  });

  it("explains a refused install on return", async () => {
    search.value = new URLSearchParams({ provider: "github", error: "precondition_failed" });
    mockApi({ ...BASE, "GET /api/v1/connections/github": { status: 200, body: github([]) } });
    renderWithQuery(<ConnectionsView />);
    expect(await screen.findByText(/more than read access/)).toBeInTheDocument();
  });
});

describe("GitHub status words", () => {
  it("reports facts and counts, never judgements", () => {
    const now = new Date("2026-03-16T10:00:00Z");
    const quiet = repo({
      source_id: "s",
      collecting: true,
      retained_data: "usable",
      items: 1,
      sync: { ...UP_TO_DATE, last_success_at: "2026-02-20T10:00:00Z", next_sync_at: null },
    });
    const words = [repositoryView(quiet)?.text, repositoryView(quiet)?.detail, repositoryCounts(quiet, now)].join(" ");
    expect(repositoryCounts(quiet, now)).toMatch(/^1 record · synced/);
    for (const word of ["inactive", "productiv", "effort", "fail", "slow", "behind", "lazy"]) {
      expect(words.toLowerCase()).not.toContain(word);
    }
  });

  it("names installation problems and permissions", () => {
    expect(installationProblem(installation([], { suspended: true }))).toMatch(/suspended/);
    expect(installationProblem(installation([], { status: "reauth_required", error_code: "installation_removed" }))).toMatch(
      /uninstalled/,
    );
    expect(installationProblem(installation([]))).toBeNull();
    expect(permissionText({ pull_requests: "read", contents: "read" })).toBe("Contents: read · Pull requests: read");
  });
});
