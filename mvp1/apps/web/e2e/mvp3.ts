import AxeBuilder from "@axe-core/playwright";
import { expect, type Locator, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/**
 * Shared set-up for the MVP 3 screen specs (M3-17; TC-QUAL-03): a signed-in synthetic user, the
 * API mocked in the browser, the WCAG 2.2 AA check and keyboard-only movement with a visible
 * focus at every stop. Not a spec itself (Playwright runs *.spec.ts only).
 */

export const ME = { id: "u1", email: "a@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];

export const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

export interface Call {
  method: string;
  path: string;
  body: unknown;
  headers: Record<string, string>;
}

/** Answers a request, or returns undefined to fall through to the defaults. */
export type Reply = { status: number; body?: unknown; sse?: string } | undefined;
export type Handler = (call: Call) => Reply | Promise<Reply>;

/** Mock the API: the routes given first ("METHOD /api/v1/path"), then the app's shell, then an
 * empty list for any other read. Returns every call made, in order. */
export async function mockApi(page: Page, routes: Record<string, Reply | Handler>): Promise<Call[]> {
  const calls: Call[] = [];
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const text = request.postData();
    const call: Call = { method, path, body: text ? JSON.parse(text) : undefined, headers: request.headers() };
    calls.push(call);
    const entry = routes[`${method} ${path}`];
    const reply = typeof entry === "function" ? await entry(call) : entry;
    if (reply?.sse !== undefined) {
      return route.fulfill({ status: reply.status, headers: { "content-type": "text/event-stream", "cache-control": "no-store" }, body: reply.sse });
    }
    if (reply) return json(route, reply.status, reply.body);
    if (path === "/api/v1/me") return json(route, 200, ME);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/health") return json(route, 200, { status: "ok", version: "0.1.0", environment: "test" });
    if (path === "/api/v1/notifications/stream") {
      return route.fulfill({ status: 200, headers: { "content-type": "text/event-stream", "cache-control": "no-store" }, body: "retry: 60000\n\n" });
    }
    if (path === "/api/v1/notifications" && method === "GET") return json(route, 200, { items: [], unread: 0 });
    if (method === "GET") return json(route, 200, []);
    return json(route, 404, { status: 404, code: "not_found" });
  });
  return calls;
}

/** No WCAG 2.2 A or AA violation on the page as it is now. */
export async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

/** What has focus, and whether a sighted keyboard user can see it. */
async function focused(page: Page): Promise<{ label: string; visible: boolean }> {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) return { label: "body", visible: true };
    const box = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    const label =
      el.getAttribute("aria-label") || el.textContent?.trim().slice(0, 40) || el.getAttribute("name") || el.id || el.tagName;
    return {
      label: `${el.tagName.toLowerCase()} "${label}"`,
      visible: box.width > 2 && box.height > 2 && style.visibility !== "hidden" && style.opacity !== "0",
    };
  });
}

/** Press Tab (or Shift+Tab) until `target` has focus; every stop on the way must be visible. */
export async function tabTo(page: Page, target: Locator, { back = false, max = 80 } = {}) {
  const hidden: string[] = [];
  if (await target.evaluate((el) => el === document.activeElement)) return;
  for (let i = 0; i < max; i += 1) {
    await page.keyboard.press(back ? "Shift+Tab" : "Tab");
    const stop = await focused(page);
    if (!stop.visible) hidden.push(stop.label);
    if (await target.evaluate((el) => el === document.activeElement)) {
      expect(hidden, "every Tab stop is visible").toEqual([]);
      return;
    }
  }
  throw new Error(`Tab never reached the target within ${max} presses`);
}

/** Tab to a control and press a key on it (Enter by default, Space for checkboxes and radios). */
export async function press(page: Page, target: Locator, key = "Enter", options: { back?: boolean } = {}) {
  await tabTo(page, target, options);
  await page.keyboard.press(key);
}

/** Focus stays inside an open dialog while Tab is pressed. */
export async function expectFocusTrapped(page: Page, dialog: Locator) {
  await expect.poll(() => dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true);
  for (let i = 0; i < 6; i += 1) {
    await page.keyboard.press("Tab");
    expect(await dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true);
  }
}

export const fail = { status: 500, body: { status: 500, code: "internal_error" } };
