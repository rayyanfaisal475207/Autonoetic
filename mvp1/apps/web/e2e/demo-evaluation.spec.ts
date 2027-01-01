import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/** Demo-data mode's banner and the internal evaluation view (MVP1 11). */

const ME = { id: "u1", email: "sara+demo@example.edu", display_name: "Sara", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

function run(id: string, condition: string) {
  return {
    id, world_id: "dev-01", condition, partition: "development", config_version: "unfrozen", git_sha: "abc1234def",
    model_keys: { extraction: "stub/stub-v1", answer: "stub/stub-v1" }, prompt_versions: {}, status: "succeeded", is_final: false,
    started_at: "2026-11-26T10:00:00Z", finished_at: "2026-11-26T10:03:00Z",
    metrics: { behaviour_accuracy: 0.69, answer_match_rate: 0.609, citation_accuracy: 0.929, cases: 30, answered: 14, errors: 0 },
    checks: [
      { metric: "e06_recall_at_10", label: "Retrieval Recall@10 (E06)", value: 0.7917, comparator: ">=", target: 0.85, provisional: true, passed: false },
      { metric: "e08_unsupported_rate", label: "Unsupported-claim rate (E08)", value: 0, comparator: "<=", target: 0.05, provisional: true, passed: true },
      { metric: "e12_residue", label: "Deletion residue (E12)", value: 0, comparator: "==", target: 0, provisional: false, passed: true },
    ],
  };
}

async function mockApp(page: Page, me: object) {
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/me") return json(route, 200, me);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/health") return json(route, 200, { status: "ok", version: "0.1.0", environment: "demo" });
    if (path === "/api/v1/suggestions/current") return json(route, 200, { suggestion: null, reason: "nothing_due" });
    const evaluator = (me as { roles?: string[] }).roles?.includes("evaluator");
    if (path === "/api/v1/eval/runs") {
      return evaluator ? json(route, 200, [run("r-c", "C"), run("r-b", "B")]) : json(route, 404, { status: 404, code: "not_found" });
    }
    if (path === "/api/v1/eval/runs/r-c" && evaluator) {
      return json(route, 200, { ...run("r-c", "C"), cases: [
        { case_id: "Q-001", output: { status: "answered", answer: "Saturday 14 March 2026" }, scores: { behaviour: { behaviour_correct: true }, e06: { recall_at_10: 1 } }, latency_ms: 12, error: null },
        { case_id: "Q-017", output: { status: "answered", answer: "Saturday 7 March 2026" }, scores: { behaviour: { behaviour_correct: false }, e06: { recall_at_10: 0.5 } }, latency_ms: 12, error: null },
      ] });
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

test("a demo evaluator sees the Demo data banner everywhere and the latest run", async ({ page }) => {
  await mockApp(page, { ...ME, roles: ["evaluator"], demo_world: "dev-01" });
  await page.goto("/");
  const banner = page.getByRole("note", { name: "Demo data" });
  await expect(banner).toContainText("synthetic world DEV-01");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Evaluation" }).click();
  await expect(banner).toBeVisible(); // persistent across pages

  const targets = page.getByRole("region", { name: "Targets" });
  await expect(targets.getByRole("listitem").filter({ hasText: "Recall@10" })).toContainText("Below target");
  await expect(targets.getByRole("listitem").filter({ hasText: "Deletion residue" })).toContainText("Meets target");
  const cases = page.getByRole("region", { name: "Cases" });
  await expect(cases.getByRole("row")).toHaveCount(3);
  await cases.getByLabel("Failed only").check();
  await expect(cases.getByRole("row")).toHaveCount(2);
  await expect(cases.getByRole("rowheader", { name: "Q-017" })).toBeVisible();

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download report" }).click();
  expect((await download).suggestedFilename()).toBe("eval-dev-01-C-2026-11-26.json");
  await expectAccessible(page);
});

test("anyone else has no Evaluation link and the page says it is internal", async ({ page }) => {
  await mockApp(page, ME);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: /^Good (morning|afternoon|evening), Sara$/ })).toBeVisible();
  await expect(page.getByRole("note", { name: "Demo data" })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Evaluation" })).toHaveCount(0);
  await page.goto("/evaluation");
  await expect(page.getByText("The evaluation view is only for internal evaluators.")).toBeVisible();
  await expectAccessible(page);
});
