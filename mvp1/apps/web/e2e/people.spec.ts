import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { TERMS } from "./terms";

/**
 * MVP2 1 people and identity review in the browser (REQ-4.8-05, REQ-4.8-12, REQ-4.12-14;
 * TC-4.8-02, TC-4.8-05): the People list and search, the review queue's three answers, a merge
 * followed through to the person page and undone, a merged-away link, and person deletion,
 * each screen checked with axe. The API is mocked in the browser by a small in-memory model
 * that merges, unmerges and deletes the way the backend does (a merge is a redirect, so an
 * unmerge gives back exactly what the person had).
 */

const ME_USER = { id: "u1", email: "hira@example.edu", display_name: "Hira", timezone: "Asia/Karachi", data_class: "synthetic" };
const CONSENTS = [{ id: "c1", consent_type: "product", version: TERMS.version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }];

const id = (n: number) => `e1000000-0000-4000-8000-00000000000${n}`;
const ME = id(1);
const SARA = id(2); // from the calendar, with her address
const SARA_DOC = id(3); // the same name in a document, no address
const ALI_TA = id(4);
const ALI_GM = id(5);
const PAIR_SARA = "c1000000-0000-4000-8000-000000000001";
const PAIR_ALI = "c1000000-0000-4000-8000-000000000002";

async function expectAccessible(page: Page, include?: string) {
  let builder = new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]);
  if (include) builder = builder.include(include);
  const results = await builder.analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}

const json = (route: Route, status: number, body?: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: body === undefined ? "" : JSON.stringify(body) });

interface Entity {
  id: string;
  name: string;
  emails: string[];
  isSelf: boolean;
  sourceType: string;
}

interface Pair {
  id: string;
  first: string; // seen more recently: merged into ``second`` on "Same person"
  second: string;
  status: "needs_review" | "merged" | "separate";
  answer: string | null;
  context: boolean;
  domain: boolean;
}

/** The backend's identity model in miniature: redirects for merges, nothing moved. */
class People {
  entities = new Map<string, Entity>([
    [ME, { id: ME, name: "Hira Siddiqui", emails: ["hira@example.edu"], isSelf: true, sourceType: "user" }],
    [SARA, { id: SARA, name: "Sara Ahmed", emails: ["sara.ahmed@example.edu"], isSelf: false, sourceType: "calendar" }],
    [SARA_DOC, { id: SARA_DOC, name: "Sara Ahmed", emails: [], isSelf: false, sourceType: "extraction" }],
    [ALI_TA, { id: ALI_TA, name: "Ali Khan", emails: ["ali.khan.ta@example.edu"], isSelf: false, sourceType: "gmail" }],
    [ALI_GM, { id: ALI_GM, name: "Ali Khan", emails: ["ali.khan@student.example.edu"], isSelf: false, sourceType: "calendar" }],
  ]);
  redirects = new Map<string, { to: string; at: string; decision: string }>();
  history: { id: string; decision: string; reason_code: string; entity_ids: string[]; created_at: string }[] = [];
  deleted = new Set<string>();
  pairs: Pair[] = [
    { id: PAIR_SARA, first: SARA_DOC, second: SARA, status: "needs_review", answer: null, context: true, domain: false },
    { id: PAIR_ALI, first: ALI_TA, second: ALI_GM, status: "needs_review", answer: null, context: true, domain: true },
  ];
  calls: { method: string; path: string; body: unknown }[] = [];

  canonical(entityId: string): string {
    let at = entityId;
    while (this.redirects.has(at)) at = this.redirects.get(at)!.to;
    return at;
  }

  members(entityId: string): string[] {
    return [...this.entities.keys()].filter((e) => this.canonical(e) === entityId);
  }

  live(): Entity[] {
    return [...this.entities.values()].filter((e) => !this.deleted.has(e.id) && !this.redirects.has(e.id));
  }

  open(): Pair[] {
    return this.pairs.filter((p) => p.status === "needs_review");
  }

  listItem(e: Entity) {
    const members = this.members(e.id);
    return {
      id: e.id, display_name: e.name, entity_type: "person", is_self: e.isSelf,
      emails: [...new Set(members.flatMap((m) => this.entities.get(m)!.emails))],
      alias_count: members.length * 2, merged_count: members.length - 1,
      open_reviews: this.open().filter((p) => [p.first, p.second].map((x) => this.canonical(x)).includes(e.id)).length,
    };
  }

  detail(opened: string) {
    const keep = this.canonical(opened);
    const e = this.entities.get(keep)!;
    const members = this.members(keep);
    const aliases = members.flatMap((m) => {
      const x = this.entities.get(m)!;
      return [
        { alias_type: "name", value: x.name, verified: false, is_role_account: false, sources: [{ source_type: x.sourceType, count: 1 }] },
        ...x.emails.map((v) => ({ alias_type: "email", value: v, verified: x.isSelf, is_role_account: false,
          sources: [{ source_type: x.sourceType, count: 1 }] })),
      ];
    });
    const seen = new Set<string>();
    return {
      id: keep, display_name: e.name, entity_type: "person", is_self: e.isSelf, status: "active",
      redirected_from: opened === keep ? null : opened,
      aliases: aliases.filter((a) => (seen.has(`${a.alias_type}:${a.value}`) ? false : seen.add(`${a.alias_type}:${a.value}`))),
      sources: [{ item_id: "i1", title: "FYP supervision meeting", item_kind: "calendar_event", source_type: "gcal_calendar" }],
      attributes: [],
      relationships: keep === SARA
        ? [{ fact_id: "f1", predicate: "supervised_by", direction: "incoming", other_entity_id: "p1", other_name: "FYP",
             claim_status: "current", evidence_count: 2 }]
        : [],
      merged_entities: members.filter((m) => m !== keep).map((m) => ({
        id: m, display_name: this.entities.get(m)!.name, merged_at: this.redirects.get(m)!.at,
        decision_id: this.redirects.get(m)!.decision,
      })),
      history: this.history.filter((h) => h.entity_ids.some((x) => members.includes(x))),
    };
  }

  reviewItem(p: Pair) {
    const side = (entityId: string) => {
      const e = this.entities.get(entityId)!;
      return { id: e.id, display_name: e.name, names: [e.name], emails: e.emails, source_types: [e.sourceType] };
    };
    return {
      id: p.id, status: p.status, answer: p.answer, score: 0.8176, band: "ask_user", policy_version: "identity-policy-v1.1",
      source_type: "gmail", context_overlap: p.context, email_domain_match: p.domain, suppressed_until: null,
      created_at: "2026-03-02T09:00:00Z", first: side(p.first), second: side(p.second),
    };
  }

  merge(gone: string, keep: string, reason: string) {
    const decision = `d${this.history.length + 1}`;
    this.redirects.set(gone, { to: keep, at: "2026-03-02T10:00:00Z", decision });
    this.history.push({ id: decision, decision: "merge", reason_code: reason, entity_ids: [gone, keep], created_at: "2026-03-02T10:00:00Z" });
  }

  unmerge(gone: string) {
    const redirect = this.redirects.get(gone)!;
    this.redirects.delete(gone);
    this.history.push({ id: `d${this.history.length + 1}`, decision: "unmerge", reason_code: "USER_UNMERGE",
      entity_ids: [gone, redirect.to], created_at: "2026-03-02T11:00:00Z" });
  }
}

async function mockApp(page: Page, people: People) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    if (method !== "GET") people.calls.push({ method, path, body: request.postData() ? request.postDataJSON() : null });
    if (path === "/api/v1/me") return json(route, 200, ME_USER);
    if (path === "/api/v1/consents") return json(route, 200, CONSENTS);
    if (path === "/api/v1/notifications") return json(route, 200, { items: [], unread: 0 });
    if (path === "/api/v1/entities" && method === "GET") {
      const q = (url.searchParams.get("q") ?? "").toLowerCase();
      const found = people.live().filter((e) => !q || e.name.toLowerCase().includes(q) || e.emails.some((m) => m.includes(q)));
      return json(route, 200, found.map((e) => people.listItem(e)));
    }
    const entity = path.match(/^\/api\/v1\/entities\/([^/]+)(\/unmerge)?$/);
    if (entity) {
      const [, entityId, unmerge] = entity;
      if (!people.entities.has(entityId!) || people.deleted.has(people.canonical(entityId!))) {
        return json(route, 404, { status: 404, code: "not_found", title: "Not found" });
      }
      if (unmerge && method === "POST") {
        people.unmerge(entityId!);
        return json(route, 200, people.listItem(people.entities.get(entityId!)!));
      }
      if (method === "DELETE") {
        for (const m of people.members(people.canonical(entityId!))) people.deleted.add(m);
        return json(route, 200, { request_id: "r1", status: "completed", residue: { postgres: 0, neo4j: 0 } });
      }
      if (method === "GET") return json(route, 200, people.detail(entityId!));
    }
    if (path === "/api/v1/identity-review" && method === "GET") {
      return json(route, 200, people.open().map((p) => people.reviewItem(p)));
    }
    const review = path.match(/^\/api\/v1\/identity-review\/([^/]+)$/);
    if (review && method === "POST") {
      const pair = people.pairs.find((p) => p.id === review[1])!;
      const { decision } = request.postDataJSON() as { decision: string };
      if (decision === "same") {
        people.merge(pair.first, pair.second, "USER_SAME");
        pair.status = "merged";
      } else {
        pair.status = "separate";
      }
      pair.answer = decision;
      return json(route, 200, people.reviewItem(pair));
    }
    return json(route, 404, { status: 404, code: "not_found" });
  });
}

test("review a duplicate, follow the merge to the person page and undo it", async ({ page }) => {
  const people = new People();
  await mockApp(page, people);
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "People" }).click();

  await expect(page).toHaveURL(/\/people$/);
  await expect(page.getByRole("heading", { level: 1, name: "People" })).toBeVisible();
  const list = page.getByRole("list", { name: "People" });
  await expect(list.getByRole("listitem")).toHaveCount(5);
  await expect(list.getByText("Possible duplicate")).toHaveCount(4);
  await expect(list.getByRole("listitem").filter({ hasText: "Hira Siddiqui" }).getByText("You")).toBeVisible();
  await expectAccessible(page);

  // Search asks the API (``?q=``) and says when nobody matches.
  const search = page.getByRole("searchbox", { name: "Find a person" });
  await search.fill("ali");
  await expect(list.getByRole("link", { name: "Ali Khan" })).toHaveCount(2);
  await expect(list.getByRole("listitem")).toHaveCount(2);
  await search.fill("nobody-here");
  await expect(page.getByText("Nobody matches that.")).toBeVisible();
  await search.fill("");
  await expect(list.getByRole("listitem")).toHaveCount(5);

  await expect(page.getByRole("heading", { name: "2 possible duplicates to review" })).toBeVisible();
  await page.getByRole("link", { name: "Review them" }).click();
  await expect(page).toHaveURL(/\/people\/review$/);
  await expect(page.getByRole("heading", { level: 1, name: "Review possible duplicates" })).toBeVisible();
  const sara = page.getByRole("article", { name: "Is Sara Ahmed the same person as Sara Ahmed?" });
  await expect(sara.getByText("sara.ahmed@example.edu")).toBeVisible();
  await expect(sara.getByText("No email address known")).toBeVisible();
  await expect(sara.getByText("Asked because The names match, and they appear in the same thread, meeting or with the same people.")).toBeVisible();
  await expect(sara.getByText(/score|0\.81/)).toHaveCount(0); // never a bare score
  await expectAccessible(page);

  await sara.getByRole("button", { name: "Same person" }).click();
  await expect(page.getByRole("status")).toHaveText("Merged. You can unmerge them from the person's page.");
  await expect(sara).toHaveCount(0);
  expect(people.calls.at(-1)).toEqual({ method: "POST", path: `/api/v1/identity-review/${PAIR_SARA}`, body: { decision: "same" } });

  // The second pair is answered from the keyboard alone.
  const ali = page.getByRole("article", { name: "Is Ali Khan the same person as Ali Khan?" });
  await expect(ali.getByText("Asked because The names match, and they appear in the same thread, meeting or with the same people, and their email addresses share a domain.")).toBeVisible();
  await ali.getByRole("button", { name: "Same person" }).focus();
  await page.keyboard.press("Tab");
  await expect(ali.getByRole("button", { name: "Different people" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("status")).toHaveText("Kept as two people. You won't be asked about them again.");
  await expect(page.getByText("Nothing to review.")).toBeVisible();
  expect(people.calls.at(-1)?.body).toEqual({ decision: "different" });
  await expectAccessible(page);

  // People: one Sara now, with the other merged in; no review waiting.
  await page.getByRole("link", { name: "People", exact: true }).first().click();
  await expect(page).toHaveURL(/\/people$/);
  await expect(list.getByRole("listitem")).toHaveCount(4);
  await expect(page.getByRole("heading", { name: /possible duplicates? to review/ })).toHaveCount(0);
  const saraRow = list.getByRole("listitem").filter({ hasText: "Sara Ahmed" });
  await expect(saraRow).toContainText("sara.ahmed@example.edu · 1 merged in");

  // A link to the merged-away person still works: it opens the person they were merged into.
  await page.goto(`/people/${SARA_DOC}`);
  await expect(page.getByRole("heading", { level: 1, name: "Sara Ahmed" })).toBeVisible();
  await expect(page.getByText("The person you opened was merged into Sara Ahmed.")).toBeVisible();

  await saraRowLink(page);
  await expect(page).toHaveURL(new RegExp(`/people/${SARA}$`));
  await expect(page.getByText("Supervises or leads FYP")).toBeVisible();
  await expect(page.getByRole("link", { name: "2 sources" })).toHaveAttribute("href", "/memory/f1");
  await expect(page.getByText("Merged: you said they are the same person")).toBeVisible();
  await expect(page.getByText(/summary/i)).toHaveCount(0); // REQ-4.12-14: no free-form summary
  await expectAccessible(page);

  // Unmerge: the dialog can be left with Escape; confirming separates them again.
  const unmerge = page.getByRole("button", { name: "Unmerge Sara Ahmed" });
  await unmerge.click();
  const dialog = page.getByRole("alertdialog", { name: "Unmerge Sara Ahmed?" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Keep merged" })).toBeFocused();
  await expectAccessible(page, '[role="alertdialog"]');
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(unmerge).toBeFocused();
  expect(people.calls.filter((c) => c.path.endsWith("/unmerge"))).toEqual([]);

  await unmerge.click();
  await dialog.getByRole("button", { name: "Unmerge" }).click();
  await expect(page.getByRole("status")).toHaveText(
    "Sara Ahmed is a separate person again, with everything they had before the merge.",
  );
  await expect(page.getByText("Nobody has been merged in.")).toBeVisible();
  expect(people.calls.at(-1)).toEqual({ method: "POST", path: `/api/v1/entities/${SARA_DOC}/unmerge`, body: null });
  await expectAccessible(page);

  await page.getByRole("link", { name: "People", exact: true }).first().click();
  await expect(list.getByRole("link", { name: "Sara Ahmed" })).toHaveCount(2);
});

async function saraRowLink(page: Page) {
  await page.goto("/people");
  await page.getByRole("list", { name: "People" }).getByRole("listitem").filter({ hasText: "1 merged in" })
    .getByRole("link", { name: "Sara Ahmed" }).click();
}

test("Not sure keeps two people apart for 30 days, also on a phone-sized screen", async ({ page }) => {
  const people = new People();
  await mockApp(page, people);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/people/review");
  const ali = page.getByRole("article", { name: "Is Ali Khan the same person as Ali Khan?" });
  await expect(ali.getByRole("group", { name: "Your answer for Ali Khan" })).toBeVisible();
  await expectAccessible(page);
  await ali.getByRole("button", { name: "Not sure" }).click();
  await expect(page.getByRole("status")).toHaveText("Kept as two people for now. You won't be asked again for 30 days.");
  expect(people.calls.at(-1)?.body).toEqual({ decision: "not_sure" });
  await expect(ali).toHaveCount(0);
  await expect(page.getByRole("article")).toHaveCount(1); // Sara's pair still waits
});

test("deleting a person removes them from People; the user can't be deleted", async ({ page }) => {
  const people = new People();
  await mockApp(page, people);

  await page.goto(`/people/${ME}`);
  await expect(page.getByRole("heading", { level: 1, name: /Hira Siddiqui/ })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 }).getByText("You")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Delete/ })).toHaveCount(0);

  await page.goto(`/people/${ALI_TA}`);
  await expect(page.getByRole("heading", { level: 1, name: "Ali Khan" })).toBeVisible();
  await expect(page.getByText("ali.khan.ta@example.edu")).toBeVisible();
  const remove = page.getByRole("button", { name: "Delete Ali Khan" });
  await remove.click();
  const dialog = page.getByRole("alertdialog", { name: "Delete Ali Khan?" });
  await expect(dialog).toContainText("won't learn them again from their email address");
  await expectAccessible(page, '[role="alertdialog"]');
  await dialog.getByRole("button", { name: "Keep" }).click(); // nothing happens; focus comes back
  await expect(dialog).toHaveCount(0);
  await expect(remove).toBeFocused();
  expect(people.calls).toEqual([]);

  await page.keyboard.press("Enter"); // the focused Delete button opens the dialog again
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Delete" }).click();

  await expect(page).toHaveURL(/\/people$/);
  const list = page.getByRole("list", { name: "People" });
  await expect(list.getByRole("listitem")).toHaveCount(4);
  await expect(list.getByText("ali.khan.ta@example.edu")).toHaveCount(0);
  expect(people.calls.at(-1)).toEqual({ method: "DELETE", path: `/api/v1/entities/${ALI_TA}`, body: null });

  // The deleted person's page says so, with a way back.
  await page.goto(`/people/${ALI_TA}`);
  await expect(page.getByRole("heading", { level: 1, name: "Person not found" })).toBeVisible();
  await expect(page.getByText("This person doesn't exist or was deleted.")).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("link", { name: "Back to People" }).click();
  await expect(page).toHaveURL(/\/people$/);
});
