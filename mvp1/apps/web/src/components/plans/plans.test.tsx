import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { expectAccessible } from "@/test/axe";
import { detail, GOAL_ID, plan, PLAN_ID, S1, S2 } from "@/test/mvp3-fixtures";
import { mockApi, renderWithQuery } from "@/test/render";

import { PlansView } from "./plans-view";

type Run = ReturnType<typeof plan>;
const decided = (from: Run, id: string, status: "scheduled" | "rejected", decision: "accept" | "reject" | "edit"): Run => {
  const p = structuredClone(from);
  p.plan.sessions = p.plan.sessions!.map((s) => (s.session_id === id ? { ...s, status, decision } : s));
  return p;
};

describe("PlansView", () => {
  it("shows sessions with their reasons and evidence, and accepts, edits and rejects them", async () => {
    let current = plan();
    const calls = mockApi({
      "GET /api/v1/plans": () => ({ status: 200, body: [current] }),
      [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: detail() },
      [`POST /api/v1/plans/${PLAN_ID}/sessions/${S1}/accept`]: (call) => {
        current = decided(current, S1, "scheduled", call.body ? "edit" : "accept");
        return { status: 200, body: current };
      },
      [`POST /api/v1/plans/${PLAN_ID}/sessions/${S2}/reject`]: () => {
        current = decided(current, S2, "rejected", "reject");
        return { status: 200, body: current };
      },
    });
    const view = renderWithQuery(<PlansView />);
    const user = userEvent.setup();
    expect(await screen.findByText(/Why: thesis is due first; you are free then/)).toBeInTheDocument();
    expect(screen.getByText(/you asked to plan your week. Nothing is scheduled until you accept it./)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "your usual work time (observed)" })[0]).toHaveAttribute("href", "/observations");
    await expectAccessible(view.container);

    // A citation opens the quote it rests on.
    await user.click(screen.getAllByRole("button", { name: /Evidence 1 for Revise section 3.2/ })[0]!);
    const evidence = await screen.findByRole("dialog", { name: "Evidence 1" });
    expect(evidence).toHaveTextContent("Chapter 3 must reach the supervisor by 15 March.");
    await user.keyboard("{Escape}");

    // Edit: accept at the user's own times.
    await user.click(screen.getByRole("button", { name: /^Edit Revise section 3.2/ }));
    const edit = await screen.findByRole("dialog", { name: "Change this session" });
    const start = within(edit).getByLabelText("Start");
    await user.clear(start);
    await user.type(start, "2099-03-01T18:00");
    await user.click(within(edit).getByRole("button", { name: "Save and accept" }));
    expect(await screen.findByText("Accepted at your times")).toBeInTheDocument();
    const accept = calls.find((c) => c.path.endsWith(`${S1}/accept`))!;
    expect(accept.body).toMatchObject({ start: new Date("2099-03-01T18:00").toISOString() });

    await user.click(screen.getByRole("button", { name: /^Reject Results section/ }));
    expect(await screen.findByText("Rejected")).toBeInTheDocument();
  });

  it("adds an accepted session to the calendar as a draft only", async () => {
    mockApi({
      "GET /api/v1/plans": { status: 200, body: [decided(plan(), S1, "scheduled", "accept")] },
      [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: detail() },
      [`POST /api/v1/plans/${PLAN_ID}/sessions/${S1}/calendar`]: {
        status: 200,
        body: { session_id: S1, calendar_draft_at: "2027-02-28T14:00:00Z", provider_write: false },
      },
    });
    renderWithQuery(<PlansView />);
    const user = userEvent.setup();
    // Adding to a calendar is a separate step that writes nothing to the provider (D-03).
    await user.click(await screen.findByRole("button", { name: /^Add Revise section 3.2 .* to calendar/ }));
    const draft = await screen.findByRole("alertdialog", { name: "Add to calendar?" });
    expect(draft).toHaveTextContent("Nothing is written to your Google Calendar yet.");
    await user.click(within(draft).getByRole("button", { name: "Save draft" }));
    expect(await screen.findByText("Calendar draft saved. Nothing was written to your Google Calendar.")).toBeInTheDocument();
  });

  it("shows what can't fit, competing goals, and why the other plan was not chosen", async () => {
    mockApi({
      "GET /api/v1/plans": { status: 200, body: [plan()] },
      [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: detail() },
      [`GET /api/v1/plans/${PLAN_ID}/why-not`]: {
        status: 200,
        body: {
          plan_id: PLAN_ID,
          runner_up_summary: "Afternoon sessions only",
          differences: [{ factor: "preferred_time", difference: 0.4, unit: "share", worse: true, sentence: "It uses your usual work time less." }],
          only_in_runner_up: [],
          only_in_chosen: [],
        },
      },
    });
    renderWithQuery(<PlansView />);
    const user = userEvent.setup();
    const cant = await screen.findByRole("region", { name: "Can't fit" });
    expect(cant).toHaveTextContent("“Results section” (Finish thesis chapter 3) needs 2 h more than you have free before its date.");
    expect(within(cant).getByRole("link", { name: "Move the due date" })).toHaveAttribute("href", `/goals/${GOAL_ID}`);
    expect(screen.getByRole("region", { name: "Goals competing for time" })).toHaveTextContent("Suggested: put another goal later.");
    await user.click(screen.getByText("Why not this one?"));
    expect(await screen.findByText("It uses your usual work time less.")).toBeInTheDocument();
  });

  it("runs Plan my week, explains a run with no goals, and retries a failed load", async () => {
    let fail = true;
    const calls = mockApi({
      "GET /api/v1/plans": () => (fail ? { status: 500, body: { status: 500, code: "internal_error" } } : { status: 200, body: [] }),
      "POST /api/v1/plans": { status: 200, body: { run_id: "r1", status: "abstained", termination_reason: "NO_ACTIVE_GOAL", plan: null, milestone_ids: [] } },
    });
    renderWithQuery(<PlansView />);
    const user = userEvent.setup();
    expect(await screen.findByText("Your plans couldn't load")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No plan yet")).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Plan my week" })[0]!);
    expect(await screen.findByText("Add and confirm a goal first")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to Goals" })).toHaveAttribute("href", "/goals");
    await waitFor(() => expect(calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual(["/api/v1/plans"]));
  });

  it("says when a plan expired and offers no decisions", async () => {
    mockApi({
      "GET /api/v1/plans": { status: 200, body: [{ ...plan(), expires_at: "2020-01-01T00:00:00Z" }] },
      [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: detail() },
    });
    renderWithQuery(<PlansView />);
    expect(await screen.findByText("This plan expired")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Accept / })).toBeNull();
  });
});
