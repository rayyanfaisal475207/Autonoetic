import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/** The insight feed, the live header badge over SSE and the scoped snooze menu (MC5). */

const ME = { id: "u1", email: "a@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];
const N1 = "6b000000-0000-4000-8000-000000000001";
const ITEM = "1d000000-0000-4000-8000-000000000003";

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

const INSIGHT = {
  id: N1, kind: "suggestion", suggestion_id: "5a000000-0000-4000-8000-000000000001", need_type: "deadline_at_risk",
  topic_key: "deadline_at_risk:f1", title: "FYP Proposal submission is due Thursday 17:00",
  body: "Your sources state the deadline as Thursday 8 January 2026, 17:00.", created_at: "2026-01-07T06:00:00Z",
  items: [{ id: ITEM, title: "FYP proposal.txt" }],
};

interface State {
  delivered: boolean;
  read: boolean;
  streams: number;
  snoozes: object[];
}

async function mockApp(page: Page, state: State) {
  const items = () =>
    state.delivered ? [{ ...INSIGHT, status: state.read ? "read" : "unread", read_at: state.read ? "2026-01-07T07:00:00Z" : null }] : [];
  const unread = () => items().filter((n) => n.status === "unread").length;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/health") return json(route, 200, { status: "ok", version: "0.1.0", environment: "test" });
    if (path === "/api/v1/notifications/stream") {
      // One badge event per connection; "retry" makes EventSource reconnect quickly, as it does
      // in production when the server ends the stream.
      state.streams += 1;
      return route.fulfill({
        status: 200,
        headers: { "content-type": "text/event-stream", "cache-control": "no-store" },
        body: `retry: 300\nevent: notifications.badge\ndata: {"event":"notifications.badge","unread":${unread()}}\n\n`,
      });
    }
    if (path === "/api/v1/notifications") return json(route, 200, { items: items(), unread: unread() });
    if (path === `/api/v1/notifications/${N1}/read` && method === "POST") {
      state.read = true;
      return json(route, 200, items()[0]);
    }
    if (path === "/api/v1/snoozes" && method === "GET") return json(route, 200, state.snoozes);
    if (path === "/api/v1/snoozes" && method === "POST") {
      const body = request.postDataJSON() as { scope: string; target: string; hours: number };
      const row = { id: "s1", scope: body.scope, target: body.target, until: "2026-01-14T06:00:00Z", created_at: "2026-01-07T06:00:00Z" };
      state.snoozes.push(row);
      return json(route, 201, row);
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

test("the header badge follows the stream; the feed marks read and snoozes a topic", async ({ page }) => {
  const state: State = { delivered: false, read: false, streams: 0, snoozes: [] };
  await mockApp(page, state);
  await page.goto("/");
  const bell = page.getByRole("banner").getByRole("link", { name: /^Insights,/ });
  await expect(bell).toHaveAccessibleName("Insights, none unread");

  // A card is delivered: the next badge event raises the count without a reload.
  state.delivered = true;
  await expect(bell).toHaveAccessibleName("Insights, 1 unread");
  await expect(page.getByTestId("unread-badge")).toHaveText("1");
  expect(state.streams).toBeGreaterThan(1);

  await bell.click();
  await expect(page).toHaveURL(/\/insights$/);
  await expect(page.getByRole("heading", { level: 1, name: "Insights" })).toBeVisible();
  const article = page.getByRole("article", { name: INSIGHT.title });
  await expect(article.getByText("New")).toBeVisible();
  await expectAccessible(page);

  await article.getByRole("button", { name: "Mark as read" }).click();
  await expect(article.getByText("Read", { exact: true })).toBeVisible();
  await expect(bell).toHaveAccessibleName("Insights, none unread");

  await article.getByRole("button", { name: "Snooze…" }).click();
  const what = article.getByRole("group", { name: "Snooze what?" });
  await expect(what.getByRole("radio", { name: "Insights about this" })).toBeChecked();
  await article.getByRole("combobox", { name: "For" }).selectOption({ label: "1 week" });
  await expectAccessible(page);
  const sent = page.waitForRequest((r) => r.url().endsWith("/api/v1/snoozes") && r.method() === "POST");
  await article.getByRole("button", { name: "Snooze", exact: true }).click();
  expect((await sent).postDataJSON()).toEqual({ scope: "topic", target: "deadline_at_risk:f1", hours: 168 });
  await expect(article.getByRole("status")).toContainText("checked again");
  await expect(page.getByRole("region", { name: "Snoozed" }).getByText(`Insights about “${INSIGHT.title}”`)).toBeVisible();
});
