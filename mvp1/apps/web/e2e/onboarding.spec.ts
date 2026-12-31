import { expect, test } from "@playwright/test";

import { DRAFT_ID, ONBOARDING } from "../src/test/mvp3-fixtures";
import { expectAccessible, fail, mockApi, press, tabTo } from "./mvp3";

/** Onboarding (M3-17; REQ-4.13-04; TC-QUAL-03): the seven questions, one at a time, each
 * skippable, answered with the keyboard alone. */

// Each flow runs several WCAG checks and a long keyboard walk; give it room on a busy machine.
test.describe.configure({ timeout: 60_000 });

test("the interview is answered and saved with the keyboard alone", async ({ page }) => {
  const calls = await mockApi(page, {
    "GET /api/v1/onboarding": { status: 200, body: ONBOARDING },
    "POST /api/v1/onboarding": { status: 200, body: { ...ONBOARDING, status: "completed", goal_ids: [DRAFT_ID] } },
  });
  await page.goto("/onboarding");
  await expect(page.getByText("Question 1 of 7")).toBeVisible();
  await expectAccessible(page);

  await tabTo(page, page.getByLabel("What is one goal you want to reach in the next few months?"));
  await page.keyboard.type("Submit the thesis");
  await page.keyboard.press("Enter");
  // Each new question takes focus, so Tab starts from it.
  await expect(page.getByText("Question 2 of 7")).toBeFocused();
  await press(page, page.getByRole("button", { name: "Skip", exact: true })); // the date
  await tabTo(page, page.getByLabel("How will you know it is done?"));
  await page.keyboard.type("Submitted to my supervisor");
  await page.keyboard.press("Enter");
  await press(page, page.getByRole("button", { name: "Skip", exact: true })); // a second goal
  await expect(page.getByText("Question 5 of 7")).toBeFocused();
  await press(page, page.getByRole("checkbox", { name: "Evening" }), "Space");
  await press(page, page.getByRole("button", { name: "Next" }));
  await press(page, page.getByRole("button", { name: "Skip", exact: true })); // quiet hours
  await tabTo(page, page.getByRole("radio", { name: "Nothing" }));
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("radio", { name: "Only what is urgent" })).toBeChecked();
  await expectAccessible(page);
  await press(page, page.getByRole("button", { name: "Next" }));

  await expect(page.getByRole("heading", { name: "Here is what you told us" })).toBeFocused();
  await expectAccessible(page);
  await press(page, page.getByRole("button", { name: "Save", exact: true }));
  await expect(page.getByText("Saved. 1 draft goal wait for you to confirm.")).toBeVisible();
  expect(calls.find((c) => c.method === "POST")!.body).toEqual({
    answers: {
      goal: "Submit the thesis",
      goal_date: null,
      goal_done_when: "Submitted to my supervisor",
      second_goal: null,
      work_times: ["evening"],
      quiet_hours: null,
      notification_mode: "minimal",
    },
  });
  await tabTo(page, page.getByRole("link", { name: "Review goals" }));
});

test("the questions show their own error and retry", async ({ page }) => {
  let broken = true;
  await mockApi(page, { "GET /api/v1/onboarding": () => (broken ? fail : { status: 200, body: ONBOARDING }) });
  await page.goto("/onboarding");
  await expect(page.getByText("The questions couldn't load")).toBeVisible({ timeout: 15_000 });
  broken = false;
  await press(page, page.getByRole("button", { name: "Retry" }));
  await expect(page.getByText("Question 1 of 7")).toBeVisible();
});
