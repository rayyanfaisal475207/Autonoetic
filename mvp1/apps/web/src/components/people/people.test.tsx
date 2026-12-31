import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Person, PersonDetail as Detail, ReviewItem } from "@/lib/api";
import { groupByQuestion, namesText, relationText, reviewReasons } from "@/lib/people";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery, router } from "@/test/render";

import { IdentityReview } from "./identity-review";
import { PeopleView } from "./people-view";
import { PersonDetail } from "./person-detail";

const SARA = "e1000000-0000-4000-8000-000000000001";
const SARA2 = "e1000000-0000-4000-8000-000000000002";
const ME = "e1000000-0000-4000-8000-000000000009";
const PAIR = "c1000000-0000-4000-8000-000000000001";

function person(overrides: Partial<Person> = {}): Person {
  return {
    id: SARA,
    display_name: "Sara Ahmed",
    entity_type: "person",
    is_self: false,
    emails: ["sara.ahmed@example.edu"],
    alias_count: 2,
    merged_count: 0,
    open_reviews: 0,
    ...overrides,
  };
}

function detail(overrides: Partial<Detail> = {}): Detail {
  return {
    id: SARA,
    display_name: "Sara Ahmed",
    entity_type: "person",
    is_self: false,
    status: "active",
    redirected_from: null,
    aliases: [
      { alias_type: "name", value: "Sara Ahmed", verified: false, is_role_account: false,
        sources: [{ source_type: "calendar", count: 2 }, { source_type: "extraction", count: 1 }] },
      { alias_type: "email", value: "sara.ahmed@example.edu", verified: false, is_role_account: false,
        sources: [{ source_type: "gmail", count: 3 }] },
    ],
    sources: [{ item_id: "i1", title: "FYP plan.txt", item_kind: "upload", source_type: "upload" }],
    attributes: [],
    relationships: [
      { fact_id: "f1", predicate: "supervised_by", direction: "incoming", other_entity_id: "p1",
        other_name: "FYP", claim_status: "current", evidence_count: 2 },
    ],
    merged_entities: [
      { id: SARA2, display_name: "S. Ahmed", merged_at: "2026-03-02T09:00:00Z", decision_id: "d1" },
    ],
    history: [
      { id: "d1", decision: "merge", actor: "user", reason_code: "USER_SAME", entity_ids: [SARA2, SARA],
        created_at: "2026-03-02T09:00:00Z" },
    ],
    ...overrides,
  };
}

function pair(overrides: Partial<ReviewItem> = {}): ReviewItem {
  return {
    id: PAIR,
    status: "needs_review",
    answer: null,
    score: 0.8176,
    band: "ask_user",
    policy_version: "identity-policy-v1.1",
    source_type: "gmail",
    context_overlap: true,
    email_domain_match: false,
    suppressed_until: null,
    created_at: "2026-03-02T09:00:00Z",
    first: { id: SARA2, display_name: "Ali Khan", names: ["Ali Khan"], emails: ["ali.khan.ta@example.edu"],
      source_types: ["gmail"] },
    second: { id: SARA, display_name: "Ali Khan", names: ["Ali Khan"], emails: ["ali.khan@student.example.edu"],
      source_types: ["calendar"] },
    ...overrides,
  };
}

describe("PeopleView", () => {
  it("lists people with their addresses, points to waiting reviews and is accessible", async () => {
    mockApi({
      "GET /api/v1/entities": {
        status: 200,
        body: [person({ id: ME, display_name: "Me", is_self: true, emails: [] }), person({ open_reviews: 1 })],
      },
      "GET /api/v1/identity-review": { status: 200, body: [pair()] },
    });
    renderWithQuery(<PeopleView />);
    const list = await screen.findByRole("list", { name: "People" });
    expect(within(list).getByRole("link", { name: "Sara Ahmed" })).toHaveAttribute("href", `/people/${SARA}`);
    expect(within(list).getByText("Possible duplicate")).toBeInTheDocument();
    expect(within(list).getByText("You")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Review them" })).toHaveAttribute("href", "/people/review");
    await expectAccessible();
  });
});

describe("PersonDetail", () => {
  it("shows only cited aliases and relationships, and no summary", async () => {
    mockApi({ [`GET /api/v1/entities/${SARA}`]: { status: 200, body: detail() } });
    renderWithQuery(<PersonDetail entityId={SARA} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Sara Ahmed" })).toBeInTheDocument();
    expect(screen.getByText("from Calendar (2), A document (1)")).toBeInTheDocument();
    expect(screen.getByText("Supervises or leads FYP")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "2 sources" })).toHaveAttribute("href", "/memory/f1");
    expect(screen.queryByText(/summary/i)).toBeNull();
    await expectAccessible();
  });

  it("unmerges after a confirmation", async () => {
    const calls = mockApi({
      [`GET /api/v1/entities/${SARA}`]: { status: 200, body: detail() },
      [`POST /api/v1/entities/${SARA2}/unmerge`]: {
        status: 200,
        body: detail({ id: SARA2, display_name: "S. Ahmed", merged_entities: [] }),
      },
    });
    renderWithQuery(<PersonDetail entityId={SARA} />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Unmerge S. Ahmed" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Unmerge S. Ahmed?" });
    await expectAccessible(dialog);
    await user.click(within(dialog).getByRole("button", { name: "Unmerge" }));
    expect(await screen.findByRole("status")).toHaveTextContent("S. Ahmed is a separate person again");
    expect(calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual([
      `/api/v1/entities/${SARA2}/unmerge`,
    ]);
  });

  it("deletes the person after a confirmation and returns to People", async () => {
    const calls = mockApi({
      [`GET /api/v1/entities/${SARA}`]: { status: 200, body: detail() },
      [`DELETE /api/v1/entities/${SARA}`]: {
        status: 200,
        body: { request_id: "r1", status: "completed", residue: { postgres: 0, neo4j: 0 } },
      },
    });
    renderWithQuery(<PersonDetail entityId={SARA} />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Delete Sara Ahmed" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Delete Sara Ahmed?" });
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/people"));
    expect(calls.some((c) => c.method === "DELETE")).toBe(true);
  });

  it("offers no delete for the user themself and says when a person is gone", async () => {
    mockApi({ [`GET /api/v1/entities/${ME}`]: { status: 200, body: detail({ id: ME, is_self: true, merged_entities: [] }) } });
    const { unmount } = renderWithQuery(<PersonDetail entityId={ME} />);
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("button", { name: /^Delete/ })).toBeNull();
    unmount();
    mockApi({ [`GET /api/v1/entities/${SARA}`]: { status: 404, body: { status: 404, code: "not_found" } } });
    renderWithQuery(<PersonDetail entityId={SARA} />);
    expect(await screen.findByRole("heading", { name: "Person not found" })).toBeInTheDocument();
  });
});

describe("IdentityReview", () => {
  it("asks Same person, Different people or Not sure and says what happens", async () => {
    let answered = false;
    const calls = mockApi({
      "GET /api/v1/identity-review": () => ({ status: 200, body: answered ? [] : [pair()] }),
      [`POST /api/v1/identity-review/${PAIR}`]: () => {
        answered = true;
        return { status: 200, body: pair({ status: "separate", answer: "not_sure" }) };
      },
    });
    renderWithQuery(<IdentityReview />);
    const card = await screen.findByRole("article", { name: "Is Ali Khan the same person as Ali Khan?" });
    expect(within(card).getByText("ali.khan.ta@example.edu")).toBeInTheDocument();
    expect(within(card).getByText(/Asked because The names match, and they appear/)).toBeInTheDocument();
    await expectAccessible();
    const user = userEvent.setup();
    await user.click(within(card).getByRole("button", { name: "Not sure" }));
    expect(await screen.findByRole("status")).toHaveTextContent("You won't be asked again for 30 days.");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ decision: "not_sure" });
    expect(await screen.findByText("Nothing to review.")).toBeInTheDocument();
  });
});

describe("IdentityReview by question", () => {
  const Q = "c1000000-0000-4000-8000-0000000000aa";
  const P2 = "c1000000-0000-4000-8000-000000000002";
  const P3 = "c1000000-0000-4000-8000-000000000003";
  const AK = "e1000000-0000-4000-8000-0000000000a1";
  const HS = "e1000000-0000-4000-8000-0000000000b1";
  const HS2 = "e1000000-0000-4000-8000-0000000000b2";
  const who = (id: string, name: string) => ({ id, display_name: name, names: [name], emails: [], source_types: ["gmail"] });
  // Ali Khan (SARA2) ~ Ali Khan (SARA) and Ali Khan (SARA) ~ A. Khan: one question of two pairs.
  const first = pair({ question_id: Q });
  const second = pair({ id: P2, question_id: Q, first: who(AK, "A. Khan"), second: first.second });
  const alone = pair({ id: P3, question_id: null, first: who(HS, "Hira Siddiqui"), second: who(HS2, "Hira S.") });

  it("groups pairs by question, keeps one alone, and keeps a question until its last pair is answered", async () => {
    const answered = new Set<string>();
    const calls = mockApi({
      "GET /api/v1/identity-review": () => ({ status: 200, body: [first, alone, second].filter((p) => !answered.has(p.id)) }),
      [`POST /api/v1/identity-review/${PAIR}`]: () => {
        answered.add(PAIR);
        return { status: 200, body: pair({ status: "separate", answer: "different", question_id: null }) };
      },
      [`POST /api/v1/identity-review/${P2}`]: () => {
        answered.add(P2);
        return { status: 200, body: { ...second, status: "separate", answer: "different", question_id: null } };
      },
    });
    renderWithQuery(<IdentityReview />);
    const user = userEvent.setup();
    const question = await screen.findByRole("region", { name: "Are any of Ali Khan, Ali Khan and A. Khan the same person?" });
    expect(within(question).getByText("1 of 2")).toBeInTheDocument();
    const parts = within(question).getAllByRole("article");
    expect(parts).toHaveLength(2);
    expect(within(parts[1]!).getByRole("heading", { level: 3, name: "Is A. Khan the same person as Ali Khan?" })).toBeInTheDocument();
    expect(within(parts[1]!).getByText("Pair 2 of 2")).toBeInTheDocument();
    // A pair with no question is a question of its own, after the first in the order given.
    const own = screen.getByRole("article", { name: "Is Hira Siddiqui the same person as Hira S.?" });
    expect(within(own).getByRole("heading", { level: 2 })).toBeInTheDocument();
    expect(within(own).getByText("2 of 2")).toBeInTheDocument();
    await expectAccessible();

    await user.click(within(parts[0]!).getByRole("button", { name: "Different people" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Kept as two people.");
    // One pair left: still the same question, now of one part.
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(2));
    const left = screen.getByRole("article", { name: "Is A. Khan the same person as Ali Khan?" });
    await user.click(within(left).getByRole("button", { name: "Different people" }));
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(1));
    expect(calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual([
      `/api/v1/identity-review/${PAIR}`,
      `/api/v1/identity-review/${P2}`,
    ]);
  });

  it("groups in the order given and names everyone once", () => {
    const questions = groupByQuestion([first, alone, second]);
    expect(questions.map((q) => q.pairs.map((p) => p.id))).toEqual([[PAIR, P2], [P3]]);
    expect(namesText(questions[0]!.people)).toBe("Ali Khan, Ali Khan and A. Khan");
    expect(namesText([{ display_name: "Sara" }, { display_name: "S. Ahmed" }])).toBe("Sara and S. Ahmed");
  });
});

describe("people text", () => {
  it("words relationships and review reasons", () => {
    expect(relationText(detail().relationships[0]!)).toBe("Supervises or leads FYP");
    expect(reviewReasons(pair({ context_overlap: false, email_domain_match: true }))).toEqual([
      "The names match",
      "their email addresses share a domain",
    ]);
  });
});
