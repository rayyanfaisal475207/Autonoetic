import { expect, test } from "@playwright/test";

import { CHECKIN_ITEM, CHECKPOINT, feedItem, goal, GOAL2_ID, NOTE1, scheduled, SUGG1, suggestion, summary } from "../src/test/mvp3-fixtures";
import { expectAccessible, expectFocusTrapped, fail, mockApi, press, tabTo } from "./mvp3";

/** The Insights feed in MVP 3 (M3-17; REQ-4.15-15, REQ-4.16-02, -03; TC-QUAL-03): band, why now,
 * "Why you see this", the controls, check-ins, what is coming up, and new items over SSE. */

// Each flow runs several WCAG checks and a long keyboard walk; give it room on a busy machine.
test.describe.configure({ timeout: 60_000 });

const routes = {
  "GET /api/v1/notifications": { status: 200, body: { items: [feedItem(), CHECKIN_ITEM], unread: 2 } },
  "GET /api/v1/suggestions": { status: 200, body: [suggestion()] },
  "GET /api/v1/goals": { status: 200, body: [summary(goal({ goal_id: GOAL2_ID, title: "HCI prototype" }))] },
  "GET /api/v1/checkpoints": { status: 200, body: [CHECKPOINT] },
  "GET /api/v1/notifications/scheduled": { status: 200, body: [scheduled()] },
};

test("an item's reasons and controls work with the keyboard alone", async ({ page }) => {
  const calls = await mockApi(page, {
    ...routes,
    "POST /api/v1/feedback": (call) => ({
      status: 200,
      body: {
        id: "fb1", feedback_type: (call.body as { feedback_type: string }).feedback_type, handler_status: "applied", result: {},
        target_id: SUGG1, target_type: "suggestion", undo_until: "2099-01-01T00:00:00Z",
      },
    }),
  });
  await page.goto("/insights");
  const item = page.getByRole("article", { name: "Thesis chapter 3: 5 h spare left" });
  await expect(item.getByText("High priority")).toBeVisible();
  await expect(item.getByText("Why now: your supervisor moved the date 3 days earlier.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Answer the check-in on the goal" })).toHaveAttribute("href", `/goals/${GOAL2_ID}#check-in`);
  await expect(page.getByRole("region", { name: "Waiting for your answer" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Coming up" })).toContainText("if it still applies then");
  await expectAccessible(page);

  await press(page, item.getByRole("button", { name: "Why you see this" }));
  const why = page.getByRole("dialog", { name: "Why you see this" });
  await expect(why).toBeVisible();
  await expectFocusTrapped(page, why);
  await expectAccessible(page);
  await page.keyboard.press("Escape");
  await expect(why).toBeHidden();

  await press(page, item.getByRole("button", { name: "Not now" }));
  await expect(item.getByText(/Okay, not now/)).toBeVisible();
  await press(page, item.getByRole("button", { name: "Yes", exact: true }));
  await expect(item.getByText(/Thanks, noted/)).toBeVisible();
  expect(calls.filter((c) => c.path === "/api/v1/feedback").map((c) => (c.body as { feedback_type: string }).feedback_type)).toEqual([
    "not_now",
    "convincing",
  ]);
  await expectAccessible(page);
});

test("a new item over the stream refreshes the feed and is announced", async ({ page }) => {
  let delivered = false;
  // The stream holds its event until the page shows the empty feed, so the order is fixed.
  let release: () => void = () => undefined;
  const ready = new Promise<void>((resolve) => (release = resolve));
  let streams = 0;
  const calls = await mockApi(page, {
    ...routes,
    "GET /api/v1/notifications": () => ({
      status: 200,
      body: delivered ? { items: [feedItem()], unread: 1 } : { items: [], unread: 0 },
    }),
    "GET /api/v1/notifications/stream": async () => {
      streams += 1;
      if (streams > 1) return { status: 200, sse: "retry: 60000\n\n" };
      await ready;
      delivered = true;
      const event = { notification_id: NOTE1, kind: "suggestion", need_type: "deadline_at_risk", interrupt: true };
      return { status: 200, sse: `retry: 60000\nevent: notification.created\ndata: ${JSON.stringify(event)}\n\n` };
    },
  });
  await page.goto("/insights");
  await expect(page.getByText("No insights yet. When a suggestion is shown, it is kept here.")).toBeVisible();
  const before = calls.filter((c) => c.path === "/api/v1/notifications").length;
  release();
  await expect(page.getByRole("article", { name: "Thesis chapter 3: 5 h spare left" })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "New in your feed: Thesis chapter 3: 5 h spare left" })).toBeAttached();
  expect(calls.filter((c) => c.path === "/api/v1/notifications").length).toBeGreaterThan(before);
});

test("each Insights panel shows its own error and retries", async ({ page }) => {
  let broken = true;
  await mockApi(page, {
    ...routes,
    "GET /api/v1/notifications/scheduled": () => (broken ? fail : { status: 200, body: [] }),
    "GET /api/v1/checkpoints": () => (broken ? fail : { status: 200, body: [] }),
  });
  await page.goto("/insights");
  await expect(page.getByText("The schedule couldn't load")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("Progress questions couldn't load")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("article", { name: "Thesis chapter 3: 5 h spare left" })).toBeVisible();
  await expectAccessible(page);
  broken = false;
  const retry = page.getByRole("region", { name: "Coming up" }).getByRole("button", { name: "Retry" });
  await tabTo(page, retry);
  await page.keyboard.press("Enter");
  await expect(page.getByText("Nothing is scheduled. Each item is checked again before it is shown.")).toBeVisible();
});
