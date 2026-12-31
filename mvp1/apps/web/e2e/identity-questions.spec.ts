import { expect, test } from "@playwright/test";

import { expectAccessible, mockApi, press } from "./mvp3";

/** People → Review by question (M3-22b, M3-17; REQ-4.8-05; TC-QUAL-03): pairs that share a
 * question are one card, each pair answered as on its own, with the keyboard alone. */

test.describe.configure({ timeout: 60_000 });

const Q = "c1000000-0000-4000-8000-0000000000aa";
const P1 = "c1000000-0000-4000-8000-000000000001";
const P2 = "c1000000-0000-4000-8000-000000000002";
const P3 = "c1000000-0000-4000-8000-000000000003";

const who = (id: string, name: string, emails: string[], source: string) => ({
  id, display_name: name, names: [name], emails, source_types: [source],
});
const ALI_TA = who("e1000000-0000-4000-8000-0000000000a1", "Ali Khan", ["ali.khan.ta@example.edu"], "gmail");
const ALI = who("e1000000-0000-4000-8000-0000000000a2", "Ali Khan", ["ali.khan@student.example.edu"], "calendar");
const AK = who("e1000000-0000-4000-8000-0000000000a3", "A. Khan", [], "gmail");
const HIRA = who("e1000000-0000-4000-8000-0000000000b1", "Hira Siddiqui", ["hira@example.edu"], "gmail");
const HIRA_S = who("e1000000-0000-4000-8000-0000000000b2", "Hira S.", [], "calendar");

const item = (id: string, question: string | null, first: object, second: object) => ({
  id, question_id: question, status: "needs_review", answer: null, score: 0.81, band: "ask_user",
  policy_version: "identity-policy-v1", source_type: "gmail", context_overlap: true, email_domain_match: false,
  suppressed_until: null, created_at: "2026-03-02T09:00:00Z", first, second,
});

test("a question of several pairs is answered pair by pair with the keyboard alone", async ({ page }) => {
  const open = new Map([
    [P1, item(P1, Q, ALI_TA, ALI)],
    [P3, item(P3, null, HIRA, HIRA_S)],
    [P2, item(P2, Q, AK, ALI)],
  ]);
  const answer = (id: string) => () => {
    const row = open.get(id)!;
    open.delete(id);
    return { status: 200, body: { ...row, status: "separate", answer: "different", question_id: null } };
  };
  const calls = await mockApi(page, {
    "GET /api/v1/identity-review": () => ({ status: 200, body: [...open.values()] }),
    [`POST /api/v1/identity-review/${P1}`]: answer(P1),
    [`POST /api/v1/identity-review/${P2}`]: answer(P2),
    [`POST /api/v1/identity-review/${P3}`]: answer(P3),
  });
  await page.goto("/people/review");
  const question = page.getByRole("region", { name: "Are any of Ali Khan, Ali Khan and A. Khan the same person?" });
  await expect(question).toContainText("These 2 pairs join the same people, so they are one question.");
  await expect(question.getByRole("article")).toHaveCount(2);
  await expect(page.getByRole("article", { name: "Is Hira Siddiqui the same person as Hira S.?" })).toContainText("2 of 2");
  await expectAccessible(page);

  // The first pair of the question, from the keyboard.
  const first = question.getByRole("article", { name: "Is Ali Khan the same person as Ali Khan?" });
  await press(page, first.getByRole("button", { name: "Different people" }));
  await expect(page.getByRole("status")).toHaveText("Kept as two people. You won't be asked about them again.");
  await expect(first).toHaveCount(0);

  // Its last pair is still asked; the question goes once it is answered.
  const last = page.getByRole("article", { name: "Is A. Khan the same person as Ali Khan?" });
  await press(page, last.getByRole("button", { name: "Different people" }));
  await expect(last).toHaveCount(0);

  // The pair on its own, with its shortcut (N for Not sure answers the first pair on the page).
  await expect(page.getByRole("article", { name: "Is Hira Siddiqui the same person as Hira S.?" })).toContainText("1 of 1");
  await page.keyboard.press("n");
  await expect(page.getByText("Nothing to review.")).toBeVisible();
  expect(calls.filter((c) => c.method === "POST").map((c) => [c.path, c.body])).toEqual([
    [`/api/v1/identity-review/${P1}`, { decision: "different" }],
    [`/api/v1/identity-review/${P2}`, { decision: "different" }],
    [`/api/v1/identity-review/${P3}`, { decision: "not_sure" }],
  ]);
  await expectAccessible(page);
});
