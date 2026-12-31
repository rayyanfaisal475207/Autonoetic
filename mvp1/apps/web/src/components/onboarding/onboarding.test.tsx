import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { expectAccessible } from "@/test/axe";
import { DRAFT_ID, ONBOARDING } from "@/test/mvp3-fixtures";
import { mockApi, renderWithQuery } from "@/test/render";

import { OnboardingView } from "./onboarding-view";

describe("OnboardingView", () => {
  it("asks one question at a time, skips what follows a skipped question, and saves the answers", async () => {
    const calls = mockApi({
      "GET /api/v1/onboarding": { status: 200, body: ONBOARDING },
      "POST /api/v1/onboarding": { status: 200, body: { ...ONBOARDING, status: "completed", goal_ids: [DRAFT_ID] } },
    });
    const view = renderWithQuery(<OnboardingView />);
    const user = userEvent.setup();
    expect(await screen.findByText("Question 1 of 7")).toBeInTheDocument();
    await expectAccessible(view.container);

    await user.type(screen.getByLabelText("What is one goal you want to reach in the next few months?"), "Submit the thesis");
    await user.click(screen.getByRole("button", { name: "Next" }));
    const heading = await screen.findByText("Question 2 of 7");
    expect(heading).toHaveFocus();
    fireEvent.change(screen.getByLabelText("When do you want to reach it?"), { target: { value: "2099-06-30" } });
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(screen.getByRole("button", { name: "Skip" })); // done when
    await user.click(screen.getByRole("button", { name: "Skip" })); // second goal
    expect(screen.getByText("Question 5 of 7")).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "Evening" }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "22:00" } });
    fireEvent.change(screen.getByLabelText("Until"), { target: { value: "07:00" } });
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(screen.getByRole("radio", { name: "A balanced amount" }));
    await user.click(screen.getByRole("button", { name: "Next" }));

    expect(await screen.findByRole("heading", { name: "Here is what you told us" })).toHaveFocus();
    expect(screen.getByText("Submit the thesis")).toBeInTheDocument();
    expect(screen.getByText("22:00–07:00")).toBeInTheDocument();
    expect(screen.getAllByText("Skipped")).toHaveLength(2);
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved. 1 draft goal wait for you to confirm.")).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.body).toEqual({
      answers: {
        goal: "Submit the thesis",
        goal_date: "2099-06-30",
        goal_done_when: null,
        second_goal: null,
        work_times: ["evening"],
        quiet_hours: { start: "22:00", end: "07:00" },
        notification_mode: "balanced",
      },
    });
  });

  it("skipping the first goal drops its date and done-when questions", async () => {
    mockApi({ "GET /api/v1/onboarding": { status: 200, body: ONBOARDING } });
    renderWithQuery(<OnboardingView />);
    const user = userEvent.setup();
    await screen.findByText("Question 1 of 7");
    await user.click(screen.getByRole("button", { name: "Skip" }));
    expect(screen.getByText("Question 2 of 5")).toBeInTheDocument();
    expect(screen.getByLabelText("Is there another goal you are working towards?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByText("Question 1 of 5")).toBeInTheDocument();
  });

  it("skips the whole interview, and retries a failed load", async () => {
    let fail = true;
    const calls = mockApi({
      "GET /api/v1/onboarding": () => (fail ? { status: 500, body: { status: 500, code: "internal_error" } } : { status: 200, body: ONBOARDING }),
      "POST /api/v1/onboarding": { status: 200, body: { ...ONBOARDING, status: "skipped" } },
    });
    renderWithQuery(<OnboardingView />);
    const user = userEvent.setup();
    expect(await screen.findByText("The questions couldn't load")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await user.click(await screen.findByRole("button", { name: "Skip all" }));
    expect(await screen.findByText("No problem. You can do this later from Goals.")).toBeInTheDocument();
    await waitFor(() => expect(calls.find((c) => c.method === "POST")!.body).toEqual({ skip: true }));
    expect(screen.getByRole("link", { name: "Review goals" })).toHaveAttribute("href", "/goals");
  });
});
