import { expect, test } from "@playwright/test";

import { OBS1, observation, SUPP1 } from "../src/test/mvp3-fixtures";
import { expectAccessible, expectFocusTrapped, fail, mockApi, press, tabTo } from "./mvp3";

/** Observations (M3-17; REQ-4.14-07; TC-QUAL-03): correct, stop and use again with the keyboard
 * alone, and no WCAG 2.2 AA violation. */

// Each flow runs several WCAG checks and a long keyboard walk; give it room on a busy machine.
test.describe.configure({ timeout: 60_000 });

test("a pattern is corrected, stopped and used again with the keyboard alone", async ({ page }) => {
  let suppressed = false;
  const calls = await mockApi(page, {
    "GET /api/v1/observations": () => ({
      status: 200,
      body: [observation({}, suppressed ? { suppressed: true, suppression_id: SUPP1, usable_for_scheduling: false } : {})],
    }),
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
        preference_id: "a3000000-0000-4000-8000-000000000001", observation_id: OBS1, observation_type: "preferred_work_window",
        subject: null, updated_at: "2027-03-01T10:00:00Z", value: { part_of_day: "afternoon" },
      },
    },
    [`POST /api/v1/observations/${OBS1}/suppress`]: () => {
      suppressed = true;
      return {
        status: 200,
        body: { suppression_id: SUPP1, mode: "suppress", observation_id: OBS1, observation_type: "preferred_work_window", subject: null, created_at: "2027-03-01T10:00:00Z" },
      };
    },
    [`DELETE /api/v1/observations/suppressions/${SUPP1}`]: () => {
      suppressed = false;
      return { status: 204 };
    },
  });
  await page.goto("/observations");
  await expect(page.getByText(/concentrated on weekdays between 20:00 and 23:00/)).toBeVisible();
  await expectAccessible(page);

  // "How sure is this?" opens with Enter.
  await press(page, page.getByText("How sure is this?"));
  await expect(page.getByText(/Confidence 0.61/)).toBeVisible();
  await expect(page.getByText(/14 document edits/)).toBeVisible();

  await press(page, page.getByRole("button", { name: "That's not right" }));
  await tabTo(page, page.getByRole("radio", { name: "Mornings" }));
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("radio", { name: "Afternoons" })).toBeChecked();
  await expectAccessible(page);
  await press(page, page.getByRole("button", { name: "Save my preference" }));
  await expect.poll(() => calls.find((c) => c.path.endsWith("/correct"))?.body).toEqual({ value: { part_of_day: "afternoon" } });

  await press(page, page.getByRole("button", { name: "Stop using" }));
  const stop = page.getByRole("alertdialog", { name: "Stop using this?" });
  await expectFocusTrapped(page, stop);
  await press(page, stop.getByRole("button", { name: "Stop using" }));
  await expect(stop).toBeHidden();

  // Tabs move with the arrow keys.
  await tabTo(page, page.getByRole("tab", { name: /^In use/ }), { back: true });
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Not used now (1)" })).toHaveAttribute("aria-selected", "true");
  await press(page, page.getByRole("button", { name: "Use it again" }));
  await expect.poll(() => calls.some((c) => c.method === "DELETE")).toBe(true);
  await expectAccessible(page);
});

test("the observations list shows its own error and retries", async ({ page }) => {
  let broken = true;
  await mockApi(page, {
    "GET /api/v1/observations": () => (broken ? fail : { status: 200, body: [] }),
    "GET /api/v1/observations/preferences": { status: 200, body: [] },
  });
  await page.goto("/observations");
  await expect(page.getByText("Observations couldn't load")).toBeVisible({ timeout: 15_000 });
  await expectAccessible(page);
  broken = false;
  await press(page, page.getByRole("button", { name: "Retry" }));
  await expect(page.getByText("No patterns yet")).toBeVisible();
});
