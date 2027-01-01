import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/**
 * MVP2 7 commitments in the browser (REQ-4.12-08, REQ-4.19-04, REQ-4.19-05; wireframes §13):
 * an unclear owner stays "Owner unclear" until the user picks one, "Not mine" and "Awaiting
 * others" are the user's view only, and every write sends the version it read. The API is
 * mocked in the browser by a small model that applies the answers the way the backend does.
 */

const ME_USER = { id: "u1", email: "hira@example.edu", display_name: "Hira", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];

const ME = { id: "e1000000-0000-4000-8000-000000000009", name: "I", entity_type: "person", is_self: true };
const SARA = { id: "e1000000-0000-4000-8000-000000000001", name: "Sara Ahmed", entity_type: "person", is_self: false };
const ALI = { id: "e1000000-0000-4000-8000-000000000002", name: "Ali Khan", entity_type: "person", is_self: false };
const QUOTE = "c2000000-0000-4000-8000-000000000001";
const CHARTER = "c2000000-0000-4000-8000-000000000002";
const ROOM = "c2000000-0000-4000-8000-000000000003";

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

type Row = Record<string, unknown> & { id: string; state: string; status: string; row_version: number };

function evidence(n: number, quote: string, title: string) {
  return { evidence_id: `ev${n}`, document_id: `d${n}`, document_title: title, quote, role: "supports", version_no: 1 };
}

function base(overrides: Partial<Row>): Row {
  return {
    id: QUOTE, description: "", state: "mine", owner: null, owner_confidence: 0.9, owner_confirmed: false,
    uncertain: false, counterparty: null, due_at: null, due_date: null, due_precision: "none", due_confirmed: false,
    status: "open", confirmation: "proposed", reminders: false, owner_choices: [ME], evidence: [], row_version: 1,
    ...overrides,
  };
}

/** The backend's commitment answers in miniature. */
class Commitments {
  rows: Row[] = [
    base({ id: QUOTE, description: "Send the vendor quote", state: "awaiting_others", owner: SARA, counterparty: ME,
      due_date: "2026-12-17", due_precision: "date", owner_choices: [ME, SARA],
      evidence: [evidence(1, "Sara will send the vendor quote by Thursday", "vendor.eml")] }),
    base({ id: CHARTER, description: "Share the revised charter", state: "owner_unclear", uncertain: true,
      owner_confidence: 0.4, due_date: "2026-12-14", due_precision: "date", owner_choices: [ME, ALI],
      evidence: [evidence(2, "I'll get the charter over before the review", "review notes.txt")] }),
    base({ id: ROOM, description: "Book the demo room", state: "mine", owner: ME,
      evidence: [evidence(3, "I will book the demo room", "notes.txt")] }),
  ];
  writes: { method: string; path: string; body: unknown; ifMatch: string | undefined }[] = [];

  list(view: string, status: string): Row[] {
    return this.rows.filter((r) => (view === "all" || r.state === view) && (status === "all" || r.status === status));
  }

  update(id: string, change: Partial<Row>): Row {
    const row = this.rows.find((r) => r.id === id)!;
    Object.assign(row, change, { row_version: row.row_version + 1 });
    return row;
  }
}

async function mockApp(page: Page, model: Commitments) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    if (path === "/api/v1/me") return json(route, 200, ME_USER);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/notifications") return json(route, 200, { items: [], unread: 0 });
    if (path === "/api/v1/commitments" && method === "GET") {
      return json(route, 200, model.list(url.searchParams.get("view") ?? "all", url.searchParams.get("status") ?? "open"));
    }
    const match = path.match(/^\/api\/v1\/commitments\/([^/]+)(\/confirm|\/not-mine)?$/);
    if (match) {
      const [, id, action] = match;
      const body = (request.postData() ? request.postDataJSON() : {}) as Record<string, unknown>;
      const ifMatch = request.headers()["if-match"];
      model.writes.push({ method, path, body, ifMatch });
      const row = model.rows.find((r) => r.id === id)!;
      if (ifMatch !== `"${row.row_version}"`) return json(route, 412, { status: 412, code: "precondition_failed" });
      if (action === "/confirm") {
        const owner = body.owner_is_me ? ME : [ME, SARA, ALI].find((e) => e.id === body.owner_entity_id) ?? row.owner;
        if (!owner) return json(route, 409, { status: 409, code: "conflict", detail: "owner_required: say who owns this." });
        const due = body.due ? { due_date: "2026-12-18", due_precision: "date", due_confirmed: true } : {};
        return json(route, 200, model.update(id!, {
          owner, uncertain: false, owner_confirmed: true, confirmation: "confirmed",
          state: (owner as { is_self: boolean }).is_self ? "mine" : "awaiting_others", ...due,
        }));
      }
      if (action === "/not-mine") {
        return json(route, 200, model.update(id!, { owner: null, uncertain: true, state: "not_mine", confirmation: "confirmed" }));
      }
      if (method === "PATCH") return json(route, 200, model.update(id!, { status: body.status as string }));
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

test("an unclear owner is asked, never guessed, and the answers move each commitment", async ({ page }) => {
  const model = new Commitments();
  await mockApp(page, model);
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Commitments" }).click();
  await expect(page).toHaveURL(/\/commitments$/);
  await expect(page.getByRole("heading", { level: 1, name: "Commitments" })).toBeVisible();

  const quote = page.getByRole("article", { name: "Send the vendor quote" });
  await expect(quote.getByText("Sara Ahmed · due Thu 17 Dec 2026")).toBeVisible();
  await expect(quote.getByText(/Autonoetic never contacts Sara Ahmed/)).toBeVisible();
  const charter = page.getByRole("article", { name: "Share the revised charter" });
  await expect(charter.getByText("Owner unclear · due Mon 14 Dec 2026")).toBeVisible();
  await expect(charter.getByRole("button", { name: "Confirm owner" })).toBeDisabled();
  await expectAccessible(page);

  // Keyboard only: pick Ali Khan and confirm.
  await charter.getByRole("radio", { name: "Me", exact: true }).focus();
  await page.keyboard.press("ArrowDown");
  await expect(charter.getByRole("radio", { name: "Ali Khan" })).toBeChecked();
  await charter.getByRole("button", { name: "Confirm owner" }).click();
  await expect(page.getByRole("status")).toHaveText("Saved: Share the revised charter is awaited from Ali Khan.");
  await expect(charter.getByText("Owner: Ali Khan (you confirmed)")).toBeVisible();

  const room = page.getByRole("article", { name: "Book the demo room" });
  await room.getByRole("button", { name: "Add a due date" }).click();
  await room.getByLabel("Due date").fill("Friday 18 December 2026");
  await room.getByRole("button", { name: "Save date" }).click();
  await expect(room.getByText("You · due Fri 18 Dec 2026")).toBeVisible();
  await room.getByRole("button", { name: "Mark done" }).click();
  await expect(page.getByRole("status")).toHaveText("Marked done: Book the demo room.");
  await expect(room).toHaveCount(0); // the Open filter hides it

  await page.getByLabel("Status").selectOption("done");
  await expect(page.getByRole("article", { name: "Book the demo room" }).getByRole("button", { name: "Reopen" })).toBeVisible();

  expect(model.writes.map((w) => [w.method, w.path, w.body, w.ifMatch])).toEqual([
    ["POST", `/api/v1/commitments/${CHARTER}/confirm`, { owner_entity_id: ALI.id }, '"1"'],
    ["POST", `/api/v1/commitments/${ROOM}/confirm`, { owner_is_me: true, due: "Friday 18 December 2026" }, '"1"'],
    ["PATCH", `/api/v1/commitments/${ROOM}`, { status: "done" }, '"2"'],
  ]);
});

test("Not mine is recorded without naming anyone, also on a phone-sized screen", async ({ page }) => {
  const model = new Commitments();
  await mockApp(page, model);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/commitments");
  await page.getByLabel("Whose").selectOption("owner_unclear");
  const charter = page.getByRole("article", { name: "Share the revised charter" });
  await expect(charter.getByRole("group", { name: "Who owns this?" })).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(1);
  await expectAccessible(page);
  await charter.getByRole("button", { name: "Not mine" }).click();
  await expect(page.getByRole("status")).toHaveText("Noted: Share the revised charter isn't yours.");
  await expect(page.getByText("No commitments here.")).toBeVisible();
  expect(model.writes).toEqual([
    { method: "POST", path: `/api/v1/commitments/${CHARTER}/not-mine`, body: {}, ifMatch: '"1"' },
  ]);
});
