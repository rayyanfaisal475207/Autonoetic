import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Source } from "@/lib/api";
import { mockApi, renderWithQuery } from "@/test/render";

import { SourcesView } from "./sources-view";

const PURPOSES = ["chat", "proactive", "planning", "actions", "research_export"] as const;

function source(overrides: Partial<Source> = {}): Source {
  const permissions = { chat: true, proactive: true, planning: true, actions: false, research_export: false };
  return {
    id: "11111111-1111-4111-8111-111111111111",
    source_type: "upload",
    display_name: "Uploaded documents",
    connection_status: "connected",
    retained_data_policy: "usable",
    retrieval_blocked_reason: "none",
    collection_started_at: "2026-11-20T09:00:00Z",
    permissions,
    eligible: { ...permissions },
    ...overrides,
  };
}

function row(name: string) {
  return screen.getByRole("row", { name: new RegExp(`^${name}`) });
}

describe("SourcesView", () => {
  it("shows each purpose's choice and what the server says is in use", async () => {
    mockApi({ "GET /api/v1/sources": { status: 200, body: [source()] } });
    renderWithQuery(<SourcesView />);
    expect(await screen.findByRole("heading", { name: "Uploaded documents" })).toBeInTheDocument();
    expect(within(row("Chat")).getByRole("switch")).toBeChecked();
    expect(within(row("Chat")).getByText("In use")).toBeInTheDocument();
    expect(within(row("Actions")).getByRole("switch")).not.toBeChecked();
    expect(within(row("Actions")).getByText(/Not used: you haven't allowed it/)).toBeInTheDocument();
    expect(screen.getAllByRole("switch")).toHaveLength(PURPOSES.length);
  });

  it("denies a purpose and shows the server's recomputed eligibility", async () => {
    const calls = mockApi({
      "GET /api/v1/sources": { status: 200, body: [source()] },
      "POST /api/v1/sources/11111111-1111-4111-8111-111111111111/permissions/chat/deny": {
        status: 200,
        body: source({
          permissions: { chat: false, proactive: true, planning: true, actions: false, research_export: false },
          eligible: { chat: false, proactive: true, planning: true, actions: false, research_export: false },
        }),
      },
    });
    renderWithQuery(<SourcesView />);
    await userEvent.click(within(await screen.findByRole("row", { name: /^Chat/ })).getByRole("switch"));
    expect(await within(row("Chat")).findByText(/Not used: you haven't allowed it/)).toBeInTheDocument();
    expect(within(row("Chat")).getByRole("switch")).not.toBeChecked();
    const deny = calls.find((c) => c.path.endsWith("/chat/deny"));
    expect(deny?.method).toBe("POST");
    expect(deny?.idempotencyKey).toBeTruthy();
  });

  it("never overrides the server: allowed but blocked stays 'not used' with the reason", async () => {
    mockApi({
      "GET /api/v1/sources": {
        status: 200,
        body: [
          source({
            source_type: "gcal_calendar",
            display_name: "FYP group",
            retrieval_blocked_reason: "permission_lost",
            eligible: { chat: false, proactive: false, planning: false, actions: false, research_export: false },
          }),
        ],
      },
    });
    renderWithQuery(<SourcesView />);
    expect(await screen.findByRole("heading", { name: "Google Calendar · FYP group" })).toBeInTheDocument();
    expect(within(row("Chat")).getByRole("switch")).toBeChecked();
    expect(within(row("Chat")).getByText(/access was lost at the provider/)).toBeInTheDocument();
  });

  it("reports a failed change next to the switch", async () => {
    mockApi({
      "GET /api/v1/sources": { status: 200, body: [source()] },
      "POST /api/v1/sources/11111111-1111-4111-8111-111111111111/permissions/planning/deny": {
        status: 500,
        body: { status: 500, code: "internal_error" },
      },
    });
    renderWithQuery(<SourcesView />);
    await userEvent.click(within(await screen.findByRole("row", { name: /^Planning/ })).getByRole("switch"));
    expect(await within(row("Planning")).findByRole("alert")).toHaveTextContent("Something went wrong on our side");
    expect(within(row("Planning")).getByRole("switch")).toBeChecked();
  });

  it("explains withdrawn terms instead of an error", async () => {
    mockApi({ "GET /api/v1/sources": { status: 403, body: { status: 403, code: "consent_required" } } });
    renderWithQuery(<SourcesView />);
    expect(await screen.findByText("Not available while the product terms are withdrawn")).toBeInTheDocument();
  });
});
