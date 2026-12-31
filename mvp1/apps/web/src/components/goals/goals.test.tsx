import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { DocumentRow } from "@/components/documents/document-row";
import { expectAccessible } from "@/test/axe";
import {
  CHECKPOINT,
  CHECKPOINT_ID,
  detail,
  DOC_ID,
  DRAFT_ID,
  goal,
  GOAL_ID,
  M2,
  M3,
  milestone,
  PROPOSAL,
  PROPOSAL_ID,
  summary,
} from "@/test/mvp3-fixtures";
import { mockApi, renderWithQuery, router } from "@/test/render";

import { GoalDetail } from "./goal-detail";
import { GoalsView } from "./goals-view";

const DRAFT = goal({ goal_id: DRAFT_ID, title: "Present the poster", status: "draft", completion_condition: null, origin: "extraction_confirmed" });

describe("GoalsView", () => {
  it("lists goals by status, creates a draft and confirms it with its completion condition", async () => {
    const created = detail({ goal: goal({ goal_id: DRAFT_ID, title: "Learn Figma", status: "draft", completion_condition: "One prototype done" }) });
    const calls = mockApi({
      "GET /api/v1/goals": { status: 200, body: [summary(goal()), summary(DRAFT, { milestones_total: 0, milestones_done: 0 })] },
      "GET /api/v1/goals/proposals": { status: 200, body: [] },
      "POST /api/v1/goals": { status: 201, body: created },
      [`POST /api/v1/goals/${DRAFT_ID}/confirm`]: { status: 200, body: detail({ goal: goal({ ...created.goal, status: "active" }) }) },
    });
    const view = renderWithQuery(<GoalsView />);
    const user = userEvent.setup();
    expect(await screen.findByRole("link", { name: "Finish thesis chapter 3" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Waiting for you (1)" })).toBeInTheDocument();
    await expectAccessible(view.container);

    await user.click(screen.getByRole("button", { name: "New goal" }));
    const dialog = await screen.findByRole("dialog", { name: "New goal" });
    await user.type(within(dialog).getByLabelText("Goal"), "Learn Figma");
    await user.click(within(dialog).getByLabelText("No due date"));
    await user.type(within(dialog).getByLabelText("Done when"), "One prototype done");
    await user.click(within(dialog).getByRole("button", { name: "Save as draft" }));

    const confirm = await screen.findByRole("alertdialog", { name: "Start this goal?" });
    expect(confirm).toHaveTextContent("Done when: One prototype done");
    await user.click(within(confirm).getByRole("button", { name: "Confirm goal and completion condition" }));
    await waitFor(() => expect(calls.some((c) => c.path === `/api/v1/goals/${DRAFT_ID}/confirm`)).toBe(true));

    const post = calls.find((c) => c.method === "POST" && c.path === "/api/v1/goals")!;
    expect(post.body).toMatchObject({ title: "Learn Figma", target_date: null, completion_condition: "One prototype done" });
    expect(post.idempotencyKey).toBeTruthy();
    const confirmCall = calls.find((c) => c.path === `/api/v1/goals/${DRAFT_ID}/confirm`)!;
    expect(confirmCall.headers.get("if-match")).toBe('"3"');
    expect(confirmCall.body).toEqual({ confirm_completion_condition: true });
  });

  it("shows goals found in sources with their text, takes one as a draft or rejects one", async () => {
    const taken = detail({ goal: goal({ goal_id: DRAFT_ID, status: "draft" }) });
    const calls = mockApi({
      "GET /api/v1/goals": { status: 200, body: [] },
      "GET /api/v1/goals/proposals": { status: 200, body: [PROPOSAL] },
      [`POST /api/v1/goals/proposals/${PROPOSAL_ID}/accept`]: { status: 200, body: taken },
      [`POST /api/v1/goals/proposals/${PROPOSAL_ID}/reject`]: { status: 204 },
    });
    renderWithQuery(<GoalsView />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("tab", { name: "Waiting for you (1)" }));
    expect(await screen.findByText("Posters are presented on 28 March.")).toBeInTheDocument();
    expect(screen.getByText(/Suggested from “Poster guidelines.pdf”/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Not a goal of mine" }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/reject"))).toBe(true));
    await user.click(screen.getByRole("button", { name: "Review and take it" }));
    const dialog = await screen.findByRole("dialog", { name: "Take this goal" });
    await user.type(within(dialog).getByLabelText("Done when"), "Poster presented");
    await user.click(within(dialog).getByRole("button", { name: "Save as draft" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/goals/${DRAFT_ID}`));
    expect(calls.find((c) => c.path.endsWith("/accept"))!.body).toMatchObject({ title: "Present the poster", completion_condition: "Poster presented" });
  });

  it("offers the interview when there are no goals, and retries a failed list", async () => {
    let fail = true;
    mockApi({
      "GET /api/v1/goals": () => (fail ? { status: 500, body: { status: 500, code: "internal_error" } } : { status: 200, body: [] }),
      "GET /api/v1/goals/proposals": { status: 200, body: [] },
    });
    renderWithQuery(<GoalsView />);
    expect(await screen.findByText("Your goals couldn't load")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("link", { name: "Answer a few questions" })).toHaveAttribute("href", "/onboarding");
  });
});

describe("GoalDetail", () => {
  it("shows milestones on a rail, confirms a proposed one, reports a checkpoint and keeps history", async () => {
    const calls = mockApi({
      [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: detail() },
      "GET /api/v1/checkpoints": { status: 200, body: [CHECKPOINT] },
      [`POST /api/v1/milestones/${M3}/confirm`]: { status: 200, body: milestone({ milestone_id: M3, status: "planned" }).milestone },
      [`POST /api/v1/checkpoints/${CHECKPOINT_ID}`]: { status: 200, body: CHECKPOINT },
    });
    const view = renderWithQuery(<GoalDetail goalId={GOAL_ID} />);
    const user = userEvent.setup();
    const rail = await screen.findByRole("list", { name: "Milestones of Finish thesis chapter 3" });
    expect(within(rail).getByText("Done · by you")).toBeInTheDocument();
    expect(within(rail).getByText("Proposed")).toBeInTheDocument();
    expect(within(rail).getByText("After “Revise section 3.2”")).toBeInTheDocument();
    expect(screen.getByText("Chapter 3 must reach the supervisor by 15 March.")).toBeInTheDocument();
    expect(screen.getByText("Due date changed")).toBeInTheDocument();
    await expectAccessible(view.container);

    await user.click(screen.getByRole("button", { name: "Confirm milestone Results section" }));
    await waitFor(() => expect(calls.some((c) => c.path === `/api/v1/milestones/${M3}/confirm`)).toBe(true));

    const card = screen.getByRole("article", { name: "How did it go?" });
    await user.click(within(card).getByLabelText("Done"));
    await user.click(within(card).getByLabelText(/The milestone “Revise section 3.2” is finished too/));
    await user.click(within(card).getByRole("button", { name: "Save" }));
    expect(await within(card).findByText(/Saved: Done. Your plan is being updated./)).toBeInTheDocument();
    expect(calls.find((c) => c.path === `/api/v1/checkpoints/${CHECKPOINT_ID}`)!.body).toEqual({ report: "done", milestone_done: true });
  });

  it("adds a milestone and lists the ones left out with their reason", async () => {
    const calls = mockApi({
      [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: detail() },
      "GET /api/v1/checkpoints": { status: 200, body: [] },
      [`POST /api/v1/goals/${GOAL_ID}/milestones`]: {
        status: 200,
        body: { created: [], rejected: [{ ref: "0", title: "Appendix", reasons: [{ code: "OUTSIDE_GOAL_WINDOW", message: "its date is after the goal's due date" }] }] },
      },
    });
    renderWithQuery(<GoalDetail goalId={GOAL_ID} />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add milestone" }));
    const dialog = await screen.findByRole("dialog", { name: "Add a milestone" });
    await user.type(within(dialog).getByLabelText("Milestone"), "Appendix");
    await user.type(within(dialog).getByLabelText("Estimate (hours)"), "2");
    await user.click(within(dialog).getByRole("button", { name: "Add" }));
    expect(await screen.findByText("“Appendix”: its date is after the goal's due date")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({
      milestones: [{ title: "Appendix", due: null, estimate_hours: 2, completion_condition: null }],
    });
  });

  it("asks before abandoning and answers a drift check-in", async () => {
    const overdue = detail({ milestones_overdue: 1, milestones: [milestone({ milestone_id: M2 }, true)] });
    const calls = mockApi({
      [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: overdue },
      "GET /api/v1/checkpoints": { status: 200, body: [] },
      [`POST /api/v1/goals/${GOAL_ID}/check-in`]: { status: 200, body: overdue },
      [`POST /api/v1/goals/${GOAL_ID}/status`]: { status: 200, body: detail({ goal: goal({ status: "abandoned" }) }) },
    });
    renderWithQuery(<GoalDetail goalId={GOAL_ID} />);
    const user = userEvent.setup();
    const checkIn = await screen.findByRole("article", { name: "Check in: Finish thesis chapter 3" });
    expect(checkIn).toHaveTextContent("One milestone's date has passed");
    await user.click(within(checkIn).getByRole("button", { name: "Change it" }));
    await user.type(within(checkIn).getByLabelText(/New date for “Revise section 3.2”/), "2099-03-09");
    await user.click(within(checkIn).getByRole("button", { name: "Save the change" }));
    expect(await within(checkIn).findByText(/The next plan uses the new dates/)).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/check-in"))!.body).toEqual({ option: "adjust", milestones: [{ milestone_id: M2, due: "2099-03-09" }] });

    await user.click(screen.getByRole("button", { name: "Status" }));
    await user.click(await screen.findByRole("menuitem", { name: "Abandon" }));
    const alert = await screen.findByRole("alertdialog", { name: "Abandon this goal?" });
    expect(alert).toHaveTextContent("no more deadline reminders");
    await user.click(within(alert).getByRole("button", { name: "Abandon" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/status"))?.body).toEqual({ status: "abandoned" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await waitFor(() => expect(document.body.style.pointerEvents).toBe(""));
  });

  it("shows its own error with retry", async () => {
    let fail = true;
    mockApi({
      [`GET /api/v1/goals/${GOAL_ID}`]: () => (fail ? { status: 503, body: { status: 503, code: "internal_error" } } : { status: 200, body: detail() }),
      "GET /api/v1/checkpoints": { status: 200, body: [] },
    });
    renderWithQuery(<GoalDetail goalId={GOAL_ID} />);
    expect(await screen.findByText("This goal couldn't load")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("heading", { level: 1, name: /Finish thesis chapter 3/ })).toBeInTheDocument();
  });
});

describe("Deleting a document a goal rests on", () => {
  it("warns that the goal goes with it", async () => {
    const found = detail({ goal: goal({ origin: "extraction_confirmed" }) });
    mockApi({
      "GET /api/v1/goals": { status: 200, body: [summary(found.goal)] },
      [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: found },
    });
    const doc = {
      id: DOC_ID, title: "Thesis plan.pdf", status: "ready", media_type: "application/pdf", size_bytes: 1000, current_version: 2,
      created_at: "2027-02-01T00:00:00Z", updated_at: "2027-02-01T00:00:00Z", authority: "normal",
    } as unknown as Parameters<typeof DocumentRow>[0]["document"];
    renderWithQuery(<ul><DocumentRow document={doc} onDeleted={() => undefined} /></ul>);
    await userEvent.click(await screen.findByRole("button", { name: "Delete Thesis plan.pdf" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(await within(dialog).findByText("A goal is deleted with it")).toBeInTheDocument();
    expect(within(dialog).getByText(/Finish thesis chapter 3, with its 3 milestones/)).toBeInTheDocument();
  });
});
