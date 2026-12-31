import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { expectAccessible } from "@/test/axe";
import { OBS1, OBS2, observation, SUPP1 } from "@/test/mvp3-fixtures";
import { mockApi, renderWithQuery } from "@/test/render";

import { ObservationsView } from "./observations-view";

const PROJECT = observation(
  {
    observation_id: OBS2,
    observation_type: "recurring_project_sessions",
    display_text: "Over the last four weeks you worked on the thesis about 3 times a week.",
    confidence: 0.42,
    status: "candidate",
  },
  { usable_for_scheduling: false },
);

describe("ObservationsView", () => {
  it("lists patterns by use, explains how sure each is, and saves a correction", async () => {
    const calls = mockApi({
      "GET /api/v1/observations": { status: 200, body: [observation(), PROJECT] },
      "GET /api/v1/observations/preferences": { status: 200, body: [] },
      [`GET /api/v1/observations/${OBS1}`]: {
        status: 200,
        body: {
          ...observation(),
          features: [],
          preference: null,
          support: [{ activity_type: "doc.revised", events: 14, first_at: "2027-02-02T20:00:00Z", last_at: "2027-02-26T22:00:00Z" }],
        },
      },
      [`POST /api/v1/observations/${OBS1}/correct`]: {
        status: 200,
        body: {
          preference_id: "a3000000-0000-4000-8000-000000000001",
          observation_id: OBS1,
          observation_type: "preferred_work_window",
          subject: null,
          updated_at: "2027-03-01T10:00:00Z",
          value: { part_of_day: "evening" },
        },
      },
    });
    const view = renderWithQuery(<ObservationsView />);
    const user = userEvent.setup();
    expect(await screen.findByText(/concentrated on weekdays between 20:00 and 23:00/)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "In use (1)" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText(/^Used for: planning your sessions and timing suggestions · 14 activities in 3 of the weeks/)).toBeInTheDocument();
    await expectAccessible(view.container);

    await user.click(screen.getByText("How sure is this?"));
    expect(await screen.findByText(/14 document edits/)).toBeInTheDocument();
    expect(screen.getByText("Documents")).toBeInTheDocument();
    expect(screen.getByText(/Confidence 0.61: used when 0.50 or more./)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "That's not right" }));
    await user.click(screen.getByRole("radio", { name: "Evenings" }));
    await user.click(screen.getByRole("button", { name: "Save my preference" }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith(`${OBS1}/correct`))).toBe(true));
    expect(calls.find((c) => c.path.endsWith(`${OBS1}/correct`))!.body).toEqual({ value: { part_of_day: "evening" } });

    await user.click(screen.getByRole("tab", { name: "Not used now (1)" }));
    expect(await screen.findByText(/about 3 times a week/)).toBeInTheDocument();
    expect(screen.getByText(/^Not used for planning or timing now/)).toBeInTheDocument();
  });

  it("stops, uses again and deletes a pattern, each after asking", async () => {
    let suppressed = false;
    const calls = mockApi({
      "GET /api/v1/observations": () => ({
        status: 200,
        body: [observation({}, suppressed ? { suppressed: true, suppression_id: SUPP1, usable_for_scheduling: false } : {})],
      }),
      "GET /api/v1/observations/preferences": { status: 200, body: [] },
      [`POST /api/v1/observations/${OBS1}/suppress`]: () => {
        suppressed = true;
        return { status: 200, body: { suppression_id: SUPP1, mode: "suppress", observation_id: OBS1, observation_type: "preferred_work_window", subject: null, created_at: "2027-03-01T10:00:00Z" } };
      },
      [`DELETE /api/v1/observations/suppressions/${SUPP1}`]: () => {
        suppressed = false;
        return { status: 204 };
      },
      [`POST /api/v1/observations/${OBS1}/delete`]: { status: 200, body: { suppression_id: SUPP1, mode: "delete", observation_id: OBS1, observation_type: "preferred_work_window", subject: null, created_at: "2027-03-01T10:00:00Z" } },
    });
    renderWithQuery(<ObservationsView />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Stop using" }));
    const stop = await screen.findByRole("alertdialog", { name: "Stop using this?" });
    await user.click(within(stop).getByRole("button", { name: "Stop using" }));
    await user.click(await screen.findByRole("tab", { name: "Not used now (1)" }));
    await user.click(await screen.findByRole("button", { name: "Use it again" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
    await user.click(await screen.findByRole("tab", { name: "In use (1)" }));

    await user.click(await screen.findByRole("button", { name: "Delete" }));
    const del = await screen.findByRole("alertdialog", { name: "Delete this pattern?" });
    expect(del).toHaveTextContent("won't work it out again unless you allow it under Deleted rules");
    await user.click(within(del).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith(`${OBS1}/delete`))).toBe(true));
  });

  it("lists deleted rules and allows one again", async () => {
    const calls = mockApi({
      "GET /api/v1/observations": { status: 200, body: [observation()] },
      "GET /api/v1/observations/preferences": { status: 200, body: [] },
      "GET /api/v1/observations/suppressions": {
        status: 200,
        body: [{ suppression_id: SUPP1, mode: "delete", observation_id: null, observation_type: "task_completion_pattern", subject: null, created_at: "2027-02-20T10:00:00Z" }],
      },
      [`DELETE /api/v1/observations/suppressions/${SUPP1}`]: { status: 204 },
    });
    renderWithQuery(<ObservationsView />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("tab", { name: "Deleted rules" }));
    expect(await screen.findByText(/task completion pattern · deleted/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Allow again" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path.endsWith(SUPP1))).toBe(true));
  });

  it("shows an empty state, and a retry when the list fails", async () => {
    let fail = true;
    mockApi({
      "GET /api/v1/observations": () => (fail ? { status: 500, body: { status: 500, code: "internal_error" } } : { status: 200, body: [] }),
      "GET /api/v1/observations/preferences": { status: 200, body: [] },
    });
    renderWithQuery(<ObservationsView />);
    const user = userEvent.setup();
    expect(await screen.findByText("Observations couldn't load")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No patterns yet")).toBeInTheDocument();
  });
});
