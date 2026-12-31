import { expect, test } from "@playwright/test";

import { CHECKPOINT, CHECKPOINT_ID, detail, DRAFT_ID, goal, GOAL_ID, M2, milestone, summary } from "../src/test/mvp3-fixtures";
import { expectAccessible, expectFocusTrapped, fail, mockApi, press, tabTo } from "./mvp3";

/** Goals (M3-17; REQ-4.13-04, -09, -11; TC-QUAL-03): create and confirm, milestones, a
 * checkpoint and the drift check-in, with the keyboard alone and no WCAG 2.2 AA violation. */

// Each flow runs several WCAG checks and a long keyboard walk; give it room on a busy machine.
test.describe.configure({ timeout: 60_000 });

test("a goal is created and confirmed with the keyboard alone", async ({ page }) => {
  const created = detail({ goal: goal({ goal_id: DRAFT_ID, title: "Learn Figma", status: "draft", completion_condition: "One prototype done" }) });
  const calls = await mockApi(page, {
    "GET /api/v1/goals": { status: 200, body: [summary(goal())] },
    "POST /api/v1/goals": { status: 201, body: created },
    [`POST /api/v1/goals/${DRAFT_ID}/confirm`]: { status: 200, body: detail({ goal: goal({ ...created.goal, status: "active" }) }) },
  });
  await page.goto("/goals");
  await expect(page.getByRole("link", { name: "Finish thesis chapter 3" })).toBeVisible();
  await expectAccessible(page);

  await press(page, page.getByRole("button", { name: "New goal" }));
  const dialog = page.getByRole("dialog", { name: "New goal" });
  await expect(dialog).toBeVisible();
  await expectFocusTrapped(page, dialog);
  await tabTo(page, dialog.getByLabel("Goal", { exact: true }));
  await page.keyboard.type("Learn Figma");
  await press(page, dialog.getByLabel("No due date"), "Space");
  await tabTo(page, dialog.getByLabel("Done when"));
  await page.keyboard.type("One prototype done");
  await expectAccessible(page);
  await press(page, dialog.getByRole("button", { name: "Save as draft" }));

  const confirm = page.getByRole("alertdialog", { name: "Start this goal?" });
  await expect(confirm).toContainText("Done when: One prototype done");
  await press(page, confirm.getByRole("button", { name: "Confirm goal and completion condition" }));
  await expect(confirm).toBeHidden();
  await expect.poll(() => calls.find((c) => c.path === `/api/v1/goals/${DRAFT_ID}/confirm`)?.body).toEqual({ confirm_completion_condition: true });
  expect(calls.find((c) => c.method === "POST" && c.path === "/api/v1/goals")!.body).toMatchObject({
    title: "Learn Figma",
    target_date: null,
    completion_condition: "One prototype done",
  });
});

test("a checkpoint and the drift check-in are answered with the keyboard alone", async ({ page }) => {
  const overdue = detail({ milestones_overdue: 1, milestones: [milestone({ milestone_id: M2 }, true)] });
  const calls = await mockApi(page, {
    [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: overdue },
    "GET /api/v1/checkpoints": { status: 200, body: [CHECKPOINT] },
    [`POST /api/v1/checkpoints/${CHECKPOINT_ID}`]: { status: 200, body: CHECKPOINT },
    [`POST /api/v1/goals/${GOAL_ID}/check-in`]: { status: 200, body: overdue },
  });
  await page.goto(`/goals/${GOAL_ID}`);
  const checkIn = page.getByRole("article", { name: "Check in: Finish thesis chapter 3" });
  await expect(checkIn).toContainText("One milestone's date has passed");
  await expectAccessible(page);

  const card = page.getByRole("article", { name: "How did it go?" });
  // Tab stops once in a radio group; the arrow keys choose within it.
  await tabTo(page, card.getByLabel("Done", { exact: true }));
  await page.keyboard.press("ArrowDown");
  await expect(card.getByLabel("Partly")).toBeChecked();
  await press(page, card.getByRole("button", { name: "Save" }));
  await expect(card.getByText(/Saved: Partly/)).toBeVisible();
  expect(calls.find((c) => c.path === `/api/v1/checkpoints/${CHECKPOINT_ID}`)!.body).toEqual({ report: "partly", milestone_done: false });

  await press(page, checkIn.getByRole("button", { name: "Keep going: plan it again" }));
  await expect(checkIn.getByRole("status")).toBeVisible();
  expect(calls.find((c) => c.path.endsWith("/check-in"))!.body).toEqual({ option: "recommit" });
  await expectAccessible(page);
});

test("the status menu and its confirmation work from the keyboard, and Escape backs out", async ({ page }) => {
  const calls = await mockApi(page, {
    [`GET /api/v1/goals/${GOAL_ID}`]: { status: 200, body: detail() },
  });
  await page.goto(`/goals/${GOAL_ID}`);
  await press(page, page.getByRole("button", { name: "Status" }));
  const abandon = page.getByRole("menuitem", { name: "Abandon" });
  await expect(abandon).toBeVisible();
  await page.keyboard.press("ArrowDown");
  for (let i = 0; i < 5 && !(await abandon.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  const alert = page.getByRole("alertdialog", { name: "Abandon this goal?" });
  await expect(alert).toBeVisible();
  await expectFocusTrapped(page, alert);
  await page.keyboard.press("Escape");
  await expect(alert).toBeHidden();
  expect(calls.some((c) => c.path.endsWith("/status"))).toBe(false);
  // The page still takes the keyboard after the dialog closes.
  await tabTo(page, page.getByRole("button", { name: "Status" }), { back: true });
});

test("a goal that fails to load shows its own error and retries", async ({ page }) => {
  let broken = true;
  await mockApi(page, {
    [`GET /api/v1/goals/${GOAL_ID}`]: () => (broken ? fail : { status: 200, body: detail() }),
  });
  await page.goto(`/goals/${GOAL_ID}`);
  await expect(page.getByText("This goal couldn't load")).toBeVisible({ timeout: 15_000 });
  await expectAccessible(page);
  broken = false;
  await press(page, page.getByRole("button", { name: "Retry" }));
  await expect(page.getByRole("heading", { level: 1, name: /Finish thesis chapter 3/ })).toBeVisible();
});
