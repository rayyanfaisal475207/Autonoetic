import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { type Briefing, citationHref, dayText } from "@/lib/briefing";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery } from "@/test/render";

import { BriefingView } from "./briefing-view";

const EVENT = "e4000000-0000-4000-8000-000000000001";
const GOAL = "a3000000-0000-4000-8000-000000000001";
const COMMITMENT = "c2000000-0000-4000-8000-000000000001";
const SETTINGS = { local_time: "08:00", enabled: true, next_run_at: "2026-01-06T03:00:00Z" };

function briefing(overrides: Partial<Briefing> = {}): Briefing {
  return {
    id: "b5000000-0000-4000-8000-000000000001",
    local_date: "2026-01-06",
    time_zone: "Asia/Karachi",
    trigger: "scheduled",
    scope: "full",
    disclosure: null,
    schedule: [
      {
        id: `event:${EVENT}`,
        text: "10:00–11:00 Supervisor meeting",
        citations: [{ kind: "calendar_event", id: EVENT, source_item_id: null }],
        detail: {},
      },
    ],
    priorities: [
      { id: `goal:${GOAL}`, text: "Submit the FYP proposal", citations: [{ kind: "goal", id: GOAL, source_item_id: null }], detail: {} },
    ],
    deadlines: [],
    commitments: [
      {
        id: `commitment:${COMMITMENT}`,
        text: "Awaiting Sara: Send the vendor quote",
        citations: [{ kind: "commitment", id: COMMITMENT, source_item_id: null }],
        detail: { state: "awaiting_others" },
      },
    ],
    conflicts: [],
    focus: [
      {
        id: `focus:${GOAL}`,
        text: "Focus on Submit the FYP proposal in your free time 11:30–18:00",
        citations: [{ kind: "goal", id: GOAL, source_item_id: null }],
        detail: {},
      },
    ],
    generated_at: "2026-01-06T03:00:30Z",
    notification_id: null,
    config_version: "briefing-0000000000000000",
    demonstration: true,
    ...overrides,
  };
}

describe("BriefingView", () => {
  it("shows every section with its items and their citations, and is accessible", async () => {
    mockApi({
      "GET /api/v1/briefing": { status: 200, body: briefing() },
      "GET /api/v1/briefing/settings": { status: 200, body: SETTINGS },
    });
    const { container } = renderWithQuery(<BriefingView />);
    const article = await screen.findByRole("article", { name: "Briefing for Tuesday 6 January 2026" });
    expect(screen.getByText("Demonstration workflow. Nothing here is sent to anyone.")).toBeInTheDocument();
    const schedule = within(article).getByRole("region", { name: "Schedule" });
    expect(within(schedule).getByText("10:00–11:00 Supervisor meeting")).toBeInTheDocument();
    expect(within(schedule).getByRole("link", { name: "Calendar event" })).toHaveAttribute("href", "/calendar");
    const commitments = within(article).getByRole("region", { name: "Commitments" });
    expect(within(commitments).getByRole("link", { name: "Commitment" })).toHaveAttribute("href", "/commitments");
    expect(within(article).getByRole("region", { name: "Deadlines" })).toHaveTextContent("Nothing due in the next few days.");
    expect(within(article).getByText(/Focus on Submit the FYP proposal/)).toBeInTheDocument();
    expect(await screen.findByLabelText("Daily briefing at")).toHaveValue("08:00");
    await expectAccessible(container);
  });

  it("lists goals only with the disclosure when no calendar is connected", async () => {
    mockApi({
      "GET /api/v1/briefing": {
        status: 200,
        body: briefing({
          scope: "goals_only",
          disclosure: "No calendar is connected, so this briefing lists your goals only.",
          schedule: [],
          commitments: [],
          focus: [],
        }),
      },
      "GET /api/v1/briefing/settings": { status: 200, body: SETTINGS },
    });
    renderWithQuery(<BriefingView />);
    expect(await screen.findByRole("note")).toHaveTextContent("No calendar is connected");
    expect(screen.getByRole("region", { name: "Priorities" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Schedule" })).not.toBeInTheDocument();
  });

  it("asks for a briefing on demand when there is none yet, and changes the time", async () => {
    const calls = mockApi({
      "GET /api/v1/briefing": { status: 404, body: { status: 404, code: "not_found" } },
      "POST /api/v1/briefing": { status: 201, body: briefing({ trigger: "on_demand" }) },
      "GET /api/v1/briefing/settings": { status: 200, body: SETTINGS },
      "PUT /api/v1/briefing/settings": { status: 200, body: { ...SETTINGS, local_time: "07:30" } },
    });
    renderWithQuery(<BriefingView />);
    const user = userEvent.setup();
    expect(await screen.findByText(/No briefing yet/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Brief me now" }));
    expect(await screen.findByText("On demand")).toBeInTheDocument();
    const time = screen.getByLabelText("Daily briefing at");
    await user.clear(time);
    await user.type(time, "07:30");
    await user.click(screen.getByRole("button", { name: "Save time" }));
    const writes = calls.filter((c) => c.method !== "GET");
    expect(writes.map((c) => [c.method, c.path])).toEqual([
      ["POST", "/api/v1/briefing"],
      ["PUT", "/api/v1/briefing/settings"],
    ]);
    expect(writes[1]!.body).toEqual({ local_time: "07:30" });
    expect(writes.every((c) => c.idempotencyKey)).toBe(true);
  });

  it("links citations to the screen of their kind", () => {
    expect(citationHref({ kind: "conflict", id: GOAL, source_item_id: null })).toBe("/conflicts");
    expect(citationHref({ kind: "goal", id: GOAL, source_item_id: null })).toBeNull();
    expect(dayText("2026-01-08")).toBe("Thursday 8 January 2026");
  });
});
