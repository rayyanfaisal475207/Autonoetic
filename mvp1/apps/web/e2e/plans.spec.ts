import { expect, test } from "@playwright/test";

import { detail, GOAL_ID, M2, plan, PLAN_ID, S1, S2 } from "../src/test/mvp3-fixtures";
import { expectAccessible, expectFocusTrapped, fail, mockApi, press, tabTo } from "./mvp3";

/** Plans (M3-17; REQ-4.13-11, REQ-4.15-15; TC-QUAL-03): Plan my week, then each session with its
 * reason, accepted, edited or rejected; what can't fit; the other plan and why not. */

// Each flow runs several WCAG checks and a long keyboard walk; give it room on a busy machine.
test.describe.configure({ timeout: 60_000 });

type Run = ReturnType<typeof plan>;
const decide = (from: Run, id: string, status: "scheduled" | "rejected", decision: "accept" | "edit" | "reject"): Run => {
  const next = structuredClone(from);
  next.plan.sessions = next.plan.sessions!.map((s) => (s.session_id === id ? { ...s, status, decision } : s));
  return next;
};

test("Plan my week, then accept, edit and reject sessions with the keyboard alone", async ({ page }) => {
  let plans: Run[] = [];
  const calls = await mockApi(page, {
    "GET /api/v1/plans": () => ({ status: 200, body: plans }),
    "POST /api/v1/plans": () => {
      plans = [plan()];
      return { status: 200, body: { run_id: "r1", status: "completed", termination_reason: null, plan: plans[0], milestone_ids: [M2] } };
    },
    [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: detail() },
    [`POST /api/v1/plans/${PLAN_ID}/sessions/${S1}/accept`]: (call) => {
      plans = [decide(plans[0]!, S1, "scheduled", call.body ? "edit" : "accept")];
      return { status: 200, body: plans[0] };
    },
    [`POST /api/v1/plans/${PLAN_ID}/sessions/${S2}/reject`]: () => {
      plans = [decide(plans[0]!, S2, "rejected", "reject")];
      return { status: 200, body: plans[0] };
    },
  });
  await page.goto("/plans");
  await expect(page.getByText("No plan yet")).toBeVisible();
  await expectAccessible(page);

  await press(page, page.getByRole("button", { name: "Plan my week" }).first());
  await expect(page.getByText(/Why: thesis is due first; you are free then/)).toBeVisible();
  await expectAccessible(page);

  // Edit opens a dialog that keeps focus; Escape closes it without deciding.
  await press(page, page.getByRole("button", { name: /^Edit Revise section 3.2/ }));
  const edit = page.getByRole("dialog", { name: "Change this session" });
  await expect(edit).toBeVisible();
  await expectFocusTrapped(page, edit);
  await expectAccessible(page);
  await page.keyboard.press("Escape");
  await expect(edit).toBeHidden();

  await press(page, page.getByRole("button", { name: /^Accept Revise section 3.2/ }));
  await expect(page.getByText("Accepted", { exact: true })).toBeVisible();
  await press(page, page.getByRole("button", { name: /^Reject Results section/ }));
  await expect(page.getByText("Rejected", { exact: true })).toBeVisible();
  expect(calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual([
    "/api/v1/plans",
    `/api/v1/plans/${PLAN_ID}/sessions/${S1}/accept`,
    `/api/v1/plans/${PLAN_ID}/sessions/${S2}/reject`,
  ]);
  await expectAccessible(page);
});

test("what can't fit, competing goals and why not the other plan are reachable by keyboard", async ({ page }) => {
  await mockApi(page, {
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
  await page.goto("/plans");
  const cant = page.getByRole("region", { name: "Can't fit" });
  await expect(cant).toContainText("needs 2 h more than you have free");
  await tabTo(page, cant.getByRole("link", { name: "Move the due date" }));
  await expect(page.getByRole("region", { name: "Goals competing for time" })).toBeVisible();
  await press(page, page.getByText("Why not this one?"));
  await expect(page.getByText("It uses your usual work time less.")).toBeVisible();
  await expectAccessible(page);
});

test("a plan list that fails to load shows its own error and retries", async ({ page }) => {
  let broken = true;
  await mockApi(page, { "GET /api/v1/plans": () => (broken ? fail : { status: 200, body: [] }) });
  await page.goto("/plans");
  await expect(page.getByText("Your plans couldn't load")).toBeVisible({ timeout: 15_000 });
  await expectAccessible(page);
  broken = false;
  await press(page, page.getByRole("button", { name: "Retry" }));
  await expect(page.getByText("No plan yet")).toBeVisible();
});
